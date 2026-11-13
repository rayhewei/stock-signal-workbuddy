"""
A-share trend monitor (batch 3) — the 48 symbols that passed the batch-cn3
pipeline, i.e. turnover ranks 1001-2000.

WHAT IT DOES
------------
Once per trading day (GitHub Actions cron, after the Shanghai/Shenzhen close) it:
  1. downloads the forward-adjusted daily bars for each symbol from Tencent,
  2. recomputes the FROZEN strategy's state path from scratch,
  3. finds every state transition on a bar NEWER than that symbol's watermark,
  4. posts one Slack DM per transition, and
  5. advances the watermark (per symbol) and commits state/ashare3_state.json.

WHY THE PATH IS RECOMPUTED FROM SCRATCH
---------------------------------------
A frozen strategy is a pure causal function of the price history, so the whole
state path can be rebuilt deterministically on every run. The monitor therefore
never has to trust a stored position: if a run is missed — a holiday, an outage,
a week off — the path, and hence the start date and entry price of any open
trend, is still recovered exactly. The only thing that must persist is the
watermark, and it is kept PER SYMBOL so that one failing fetch can never swallow
another symbol's transition.

WHY THE HISTORY STARTS IN 2021
------------------------------
The research ran on 2021-09-30 .. 2026-09-30 (1005-1212 bars) and the state
machines use `adjust=False` EMAs, whose value at bar t depends on every earlier
bar. Fetching the identical window (rather than, say, "the last 3 years") is what
makes the rebuilt path bit-identical to the one that was verified offline; see
README "A-share monitor, part IV". Appending new bars never changes earlier
bars, so this stays true as time goes on.

DATA
----
Tencent fqkline, forward-adjusted (qfq):
    https://ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600519,day,S,E,640,qfq
The endpoint silently caps at 640 rows and returns the MOST RECENT 640 of the
range, so we paginate backwards: each page's earliest date becomes the next
page's end date, until a page comes back short. Row layout is
[date, open, close, high, low, volume].

Two hosts are tried because one of them intermittently answers with the Tencent
WAF's 501 page instead of JSON. `web.ifzq.gtimg.cn` was blocked wholesale during
this batch's data collection while `ifzq.gtimg.cn` kept working, so the order
matters and neither is assumed reliable.

One wrinkle worth stating out loud: qfq prices are re-based whenever a dividend
goes ex, so after an ex-date the historical prefix is rescaled. Every feature
these strategies use is a ratio inside the same series, so a rescaling shifts
nothing except the ratios that straddle the ex-date itself, and those recover
once the rolling window rolls past it. Prices in messages are therefore qfq
prices, which will differ from the raw quote after a dividend.

SLACK — DIRECT MESSAGE
----------------------
An incoming webhook cannot DM: it is bound to one channel at creation time. This
uses a bot token and the Web API instead:
    users.lookupByEmail   email -> user id      (or set SLACK_USER to a U... id)
    conversations.open    user id -> DM channel (idempotent, cached)
    chat.postMessage      send
Two secrets: SLACK_BOT_TOKEN (xoxb-...) and SLACK_USER (optional U.../W... id).
They are shared with the other two jobs in this repository.

USAGE
-----
  python ashare3_monitor.py                  # normal run
  python ashare3_monitor.py --dry-run        # print the messages, post nothing
  python ashare3_monitor.py --backfill 60    # report transitions in the last 60 bars
  python ashare3_monitor.py --snapshot       # one DM summarising every symbol
  python ashare3_monitor.py --seed           # set watermarks, post nothing
  python ashare3_monitor.py --status         # print the current state of every symbol
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ashare3_strategy as strategy  # noqa: E402
import earnings                              # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(HERE, "state", "ashare3_state.json")
TOKEN_ENV = "SLACK_BOT_TOKEN"
USER_ENV = "SLACK_USER"
DEFAULT_SLACK_USER = "rayhewei@gmail.com"
MOVE_THRESHOLD = 0.15
SLACK_API = "https://slack.com/api/"

# Where the rebuilt history must start, to reproduce the verified path exactly.
HISTORY_START = os.environ.get("CN_HISTORY_START", "2021-09-30")
PAGE_SIZE = 640
MAX_PAGES = 10

# The Tencent WAF intermittently answers every `fqkline` request with its 501
# page, and on 2026-10-11 it blocked both gtimg hosts at once while
#     https://proxy.finance.qq.com/ifzqgtimg/appstock/app/fqkline/get
# kept serving the identical qfqday payload (verified bar-for-bar). The host
# that last answered is remembered, so a blocked host costs one request, not one
# per page.
HOSTS = ["https://ifzq.gtimg.cn", "https://web.ifzq.gtimg.cn",
         "https://proxy.finance.qq.com/ifzqgtimg"]
_HOST_CUR = [0]

HTTP_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"),
    "Referer": "https://gu.qq.com/",
    "Accept": "application/json",
}

# errors that will not fix themselves — retrying them just wastes a run
PERMANENT_ERRORS = {
    "invalid_auth", "not_authed", "account_inactive", "token_revoked",
    "no_permission", "missing_scope", "user_not_found", "channel_not_found",
    "is_archived", "cannot_dm_bot", "cannot_dm_self", "user_disabled",
    "invalid_email", "not_in_channel", "ekm_access_denied",
}


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------
def qsym(sym: str) -> str:
    """SH600089 -> sh600089"""
    return sym[:2].lower() + sym[2:]


def _one_page(q: str, end: str, tries: int = 3):
    last = None
    for k in range(tries):
        for _ in range(len(HOSTS)):
            host = HOSTS[_HOST_CUR[0]]
            url = (f"{host}/appstock/app/fqkline/get"
                   f"?param={q},day,{HISTORY_START},{end},{PAGE_SIZE},qfq")
            try:
                req = urllib.request.Request(url, headers=HTTP_HEADERS)
                with urllib.request.urlopen(req, timeout=40) as r:
                    j = json.loads(r.read().decode("utf-8"))
                d = j["data"][q]
                key = "qfqday" if "qfqday" in d else "day"
                return d.get(key) or []
            except Exception as e:                        # noqa: BLE001
                last = e
                _HOST_CUR[0] = (_HOST_CUR[0] + 1) % len(HOSTS)
        time.sleep(1.2 * (k + 1))
    raise RuntimeError(str(last))


def fetch(sym: str) -> pd.DataFrame:
    """Full forward-adjusted daily history from HISTORY_START to today."""
    q = qsym(sym)
    merged = {}
    end = ""
    for _ in range(MAX_PAGES):
        page = _one_page(q, end)
        if not page:
            break
        for r in page:
            merged[r[0]] = r
        mind = min(r[0] for r in page)
        if len(page) < PAGE_SIZE or mind <= HISTORY_START:
            break
        end = mind
        time.sleep(0.2)
    if not merged:
        raise RuntimeError("no bars")

    rows = []
    for d in sorted(merged):
        r = merged[d]
        o, c, h, l, v = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
        if min(o, c, h, l) <= 0:
            continue
        rows.append({"date": d, "open": o, "high": h, "low": l,
                     "close": c, "volume": v})
    if not rows:
        raise RuntimeError("all rows filtered")
    df = pd.DataFrame(rows)
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.reset_index(drop=True)


# ---------------------------------------------------------------------------
# state file
# ---------------------------------------------------------------------------
def load_state() -> dict:
    if not os.path.exists(STATE_PATH):
        return {"last_date": {}, "updated_utc": None}
    with open(STATE_PATH, encoding="utf-8-sig") as f:
        st = json.load(f)
    if isinstance(st.get("last_date"), str) or st.get("last_date") is None:
        st["last_date"] = {}
    return st


def save_state(st: dict) -> None:
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    st["updated_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2, sort_keys=True, ensure_ascii=False)
        f.write("\n")


# ---------------------------------------------------------------------------
# transition detection
# ---------------------------------------------------------------------------
def find_events(df: pd.DataFrame, state: np.ndarray, after_date: str | None,
                backfill: int | None = None):
    """Transitions on bars strictly after `after_date` (or in the last N bars)."""
    dates = df["date"].tolist()
    close = df["close"].to_numpy(float)
    n = len(df)

    if backfill is not None:
        lo = max(1, n - backfill)
    elif after_date:
        lo = next((i for i, d in enumerate(dates) if d > after_date), n)
        lo = max(1, lo)
    else:
        lo = n                      # first run: report nothing, just set watermark

    events = []
    for t in range(lo, n):
        prev, cur = int(state[t - 1]), int(state[t])
        closes, opens = [], []
        for sign, word in ((1, "BULLISH"), (-1, "BEARISH")):
            started = (prev != sign and cur == sign)
            ended = (prev == sign and cur != sign)
            if not (started or ended):
                continue
            s = t
            while s > 0 and int(state[s - 1]) == sign:
                s -= 1
            entry_px, exit_px = float(close[s]), float(close[t])
            raw = exit_px / entry_px - 1.0
            signed = raw if sign == 1 else -raw
            label = ("SUCCESS" if signed >= MOVE_THRESHOLD else
                     "FAILURE" if -signed >= MOVE_THRESHOLD else "PARTIAL")
            ev = dict(kind="START" if started else "END", direction=word, sign=sign,
                      date=dates[t], start_date=dates[s],
                      entry_px=entry_px, exit_px=exit_px,
                      move_pct=signed * 100.0, label=label,
                      bars=int(t - s))
            (opens if started else closes).append(ev)
        # a leg must close before the next one opens — report ENDS first
        events.extend(closes + opens)
    return events


def label(sym: str) -> str:
    nm = strategy.NAMES.get(sym, "")
    return f"{nm} {sym}".strip() if nm else sym


CN_DIR = {1: "多头 BULLISH", -1: "空头 BEARISH", 0: "中性 NEUTRAL"}


# ---------------------------------------------------------------------------
# Slack
# ---------------------------------------------------------------------------
def render(sym: str, e: dict) -> dict:
    cfg = strategy.FROZEN[sym]
    arrow = "🔺" if e["sign"] == 1 else "🔻"
    head = (f"{arrow} *[A股] {label(sym)} — {e['direction']} trend "
            f"{'STARTED' if e['kind'] == 'START' else 'ENDED'}*")

    if e["kind"] == "START":
        body = (f"• 标的 Symbol: *{label(sym)}*\n"
                f"• 方向 Direction: *{e['direction']}*"
                f"（{'多头' if e['sign'] == 1 else '空头'}）\n"
                f"• 起始日 Start date: *{e['start_date']}*\n"
                f"• 入场价 Entry (close, 前复权): {e['entry_px']:.2f}")
    else:
        body = (f"• 标的 Symbol: *{label(sym)}*\n"
                f"• 方向 Direction: *{e['direction']}*"
                f"（{'多头' if e['sign'] == 1 else '空头'}）\n"
                f"• 区间 Span: {e['start_date']} → *{e['date']}*\n"
                f"• 价格 Entry {e['entry_px']:.2f} → Exit {e['exit_px']:.2f}\n"
                f"• 涨跌 Move over the trend: {e['move_pct']:+.2f}% ({e['label']})\n"
                f"• 持仓 Bars held: {e['bars']}")

    model = f"• 模型 Model: `{cfg['spec']}`"
    return {"text": f"{head}\n{body}\n{model}"}


class SlackError(Exception):
    """A permanent failure: the run should stop and the watermark stay put."""
    def __init__(self, method: str, err: str):
        super().__init__(f"{method}: {err}")
        self.method, self.err = method, err


def slack_call(method: str, token: str, params: dict | None = None,
               body: dict | None = None, timeout: int = 30):
    """
    One Slack Web API call -> (ok, payload, error, permanent).

    Slack answers HTTP 200 even on failure and puts the reason in
    {"ok": false, "error": "..."}, so the body decides, not the status code.
    429 carries Retry-After and is the one case worth sleeping for.
    """
    headers = {"Authorization": f"Bearer {token}",
               "User-Agent": "ashare3-trend-monitor/1.0"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(SLACK_API + method, data=data,
                                     headers=headers, method="POST")
    else:
        q = urllib.parse.urlencode(params or {})
        req = urllib.request.Request(SLACK_API + method + ("?" + q if q else ""),
                                     headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            j = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        if e.code == 429:
            try:
                time.sleep(min(float(e.headers.get("Retry-After", "2")), 30.0))
            except (TypeError, ValueError):            # noqa: PERF203
                time.sleep(2.0)
            return False, None, "ratelimited", False
        try:
            j = json.loads(raw)
        except json.JSONDecodeError:
            return False, None, f"http{e.code}: {raw[:200]}", True
    except Exception as e:                              # noqa: BLE001
        return False, None, f"network: {e}", False

    if j.get("ok"):
        return True, j, None, True
    err = str(j.get("error", "unknown_error"))
    return False, None, err, err in PERMANENT_ERRORS


def resolve_user(token: str, ref: str, cache: dict) -> str:
    """User id from a U.../W... id or an email address. Cached in the state file."""
    if cache.get("user_id"):
        return cache["user_id"]
    ref = (ref or DEFAULT_SLACK_USER).strip()
    if re.fullmatch(r"[UW][A-Z0-9]{8,}", ref):
        uid = ref
    else:
        ok, j, err, perm = slack_call("users.lookupByEmail", token,
                                      params={"email": ref})
        if not ok:
            raise SlackError("users.lookupByEmail", err) if perm else \
                RuntimeError(f"users.lookupByEmail: {err}")
        uid = j["user"]["id"]
    cache["user_id"] = uid
    return uid


def open_dm(token: str, uid: str, cache: dict) -> str:
    """DM channel id for a user. conversations.open is idempotent; result cached."""
    if cache.get("dm_channel"):
        return cache["dm_channel"]
    ok, j, err, perm = slack_call("conversations.open", token,
                                  body={"users": uid})
    if not ok:
        raise SlackError("conversations.open", err) if perm else \
            RuntimeError(f"conversations.open: {err}")
    ch = j["channel"]["id"]
    cache["dm_channel"] = ch
    return ch


def post_dm(token: str, channel: str, text: str, attempts: int = 3):
    last = None
    for k in range(attempts):
        ok, _j, err, perm = slack_call("chat.postMessage", token,
                                       body={"channel": channel, "text": text,
                                             "mrkdwn": True})
        if ok:
            return True, None
        last = err
        if perm:
            return False, err
        if k + 1 < attempts:
            time.sleep(2.0 * (k + 1))
    return False, last


# ---------------------------------------------------------------------------
def open_slack_channel(token: str, user_ref: str, cache: dict) -> str:
    try:
        uid = resolve_user(token, user_ref, cache)
        channel = open_dm(token, uid, cache)
        print(f"slack: DM to {user_ref} -> user {uid}, channel {channel}")
        return channel
    except SlackError as e:
        # permanent (bad token, missing scope) — fail loudly rather than
        # silently dropping messages and advancing the watermark
        print(f"!! slack setup failed permanently: {e}", file=sys.stderr)
        raise
    except Exception as e:                              # noqa: BLE001
        print(f"!! slack setup failed: {e}", file=sys.stderr)
        raise


def current(sym: str, df: pd.DataFrame, s: np.ndarray) -> dict:
    """State sign held at the last bar, plus the bar where that regime opened."""
    cur = int(s[-1])
    j = len(s) - 1
    while j > 0 and int(s[j - 1]) == cur:
        j -= 1
    return dict(sym=sym, date=df["date"].iloc[-1], state=cur,
                since=df["date"].iloc[j], held=int(len(s) - 1 - j))


def snapshot_text(rows: list[dict], data_date: str) -> str:
    """One DM summarising what every symbol is doing right now."""
    bull = [r for r in rows if r["state"] == 1]
    bear = [r for r in rows if r["state"] == -1]
    flat = [r for r in rows if r["state"] == 0]
    lines = [f"🇨🇳 *A 股第三批监控启动快照 / A-share batch-3 snapshot* — data date *{data_date}*",
             f"{len(rows)} symbols monitored · "
             f"{len(bull)} 多头 bullish · {len(bear)} 空头 bearish · "
             f"{len(flat)} 中性 neutral", ""]
    for title, grp in (("多头 BULLISH", bull), ("空头 BEARISH", bear),
                       ("中性 NEUTRAL", flat)):
        if not grp:
            continue
        lines.append(f"*{title}*")
        for r in sorted(grp, key=lambda x: x["sym"]):
            lines.append(f"• {label(r['sym'])}  since {r['since']} "
                         f"({r['held']} bars)  `{strategy.FROZEN[r['sym']]['spec']}`")
        lines.append("")
    lines.append("_Only state CHANGES are pushed from now on — one DM per "
                 "start/end, using the per-symbol watermark._")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="print, do not post")
    ap.add_argument("--backfill", type=int, default=None,
                    help="report transitions inside the last N bars")
    ap.add_argument("--snapshot", action="store_true",
                    help="post one summary DM for every symbol")
    ap.add_argument("--seed", action="store_true",
                    help="set every watermark to the latest bar, post nothing")
    ap.add_argument("--status", action="store_true",
                    help="print the current state of every symbol")
    ap.add_argument("--earn-days", type=int, default=30,
                    help="release-date lookback; only bars inside this window can be blocked")
    ap.add_argument("--symbols", nargs="*", default=None)
    a = ap.parse_args()

    syms = a.symbols or strategy.SYMBOLS
    if earnings.enabled():
        try:
            rel = earnings.load("cn", a.earn_days)
            print(f"[earnings] {len(rel)} tickers with a scheduled disclosure "
                  f"in the last {a.earn_days} days")
        except Exception as e:                            # noqa: BLE001
            print(f"[earnings] release feed failed ({str(e)[:90]}) - "
                  f"running WITHOUT the blackout", file=sys.stderr)
    st = load_state()
    token = os.environ.get(TOKEN_ENV, "").strip()
    user_ref = (os.environ.get(USER_ENV, "").strip() or DEFAULT_SLACK_USER)

    data = {}                       # sym -> (df, state)
    for sym in syms:
        try:
            df = fetch(sym)
        except Exception as e:                            # noqa: BLE001
            print(f"{sym}: FETCH FAILED {e}")
            continue
        data[sym] = (df, earnings.state_of(df, sym, strategy.build_state))

    if not data:
        print("!! no symbol could be fetched — nothing to do", file=sys.stderr)
        return 1

    if a.status:
        for sym, (df, s) in data.items():
            c = current(sym, df, s)
            print(f"{sym:9s} {label(sym):14s} {c['date']}  {CN_DIR[c['state']]:16s}"
                  f"since {c['since']} ({c['held']:3d} bars)  "
                  f"model={strategy.FROZEN[sym]['spec']}")
        return 0

    wm = st.get("last_date", {})

    if a.seed:
        for sym, (df, _s) in data.items():
            wm[sym] = df["date"].iloc[-1]
        st["last_date"] = wm
        save_state(st)
        print(f"seeded {len(data)} watermark(s) to the latest bar "
              f"(newest={max(v for v in wm.values() if v)})")
        return 0

    needs_slack = not a.dry_run
    if not token and needs_slack:
        print(f"!! {TOKEN_ENV} is not set — nothing will be posted. "
              f"Use --dry-run to preview.", file=sys.stderr)
        return 2

    before_slack = json.dumps(st.get("slack", {}), sort_keys=True)
    slack_cache = st.setdefault("slack", {})
    channel = None
    if needs_slack:
        try:
            channel = open_slack_channel(token, user_ref, slack_cache)
        except Exception:                                # noqa: BLE001
            return 1

    print("watermarks: " + (", ".join(f"{k}={wm.get(k)}" for k in syms) or "none"))

    if a.snapshot:
        rows = [current(sym, df, s) for sym, (df, s) in data.items()]
        txt = snapshot_text(rows, max(r["date"] for r in rows))
        print(txt)
        ok = True
        if not a.dry_run:
            ok, err = post_dm(token, channel, txt)
            if not ok:
                print(f"!! snapshot post failed: {err}", file=sys.stderr)
        # a snapshot is the moment monitoring starts: park every watermark at the
        # latest bar so the transitions it describes are not re-reported tomorrow
        if ok:
            for sym, (df, _s) in data.items():
                wm[sym] = df["date"].iloc[-1]
            if not a.dry_run:
                st["last_date"] = wm
                save_state(st)
                print(f"watermarks seeded to the latest bar for {len(data)} symbol(s)")
        return 0 if ok else 1

    total = 0
    advanced = False
    for sym, (df, s) in data.items():
        evs = find_events(df, s, None if a.backfill else wm.get(sym),
                          backfill=a.backfill)
        print(f"{sym:9s} bars={len(df):5d} last={df['date'].iloc[-1]} "
              f"state={int(s[-1]):+d} events={len(evs)}")
        all_ok = True
        for e in evs:
            msg = render(sym, e)
            print("  -> " + msg["text"].replace("\n", " | "))
            if a.dry_run:
                continue
            ok, err = post_dm(token, channel, msg["text"])
            if ok:
                total += 1
            else:
                all_ok = False      # keep the watermark so the run retries
                print(f"  !! slack post failed: {err}")
            time.sleep(0.4)
        d = df["date"].iloc[-1]
        if wm.get(sym) != d:
            if all_ok:
                wm[sym] = d
                advanced = True
            else:
                print(f"  !! {sym}: one or more posts failed — watermark held at "
                      f"{wm.get(sym)}, the transition will be retried next run")

    print(f"posted {total} message(s)")
    if not a.dry_run and not a.backfill:
        st["last_date"] = wm
        # persist even when nothing was posted: a freshly resolved user id or DM
        # channel should not have to be looked up again on every run
        if (advanced or
                json.dumps(st.get("slack", {}), sort_keys=True) != before_slack):
            save_state(st)
            print(f"watermarks now: {json.dumps(wm, sort_keys=True)}")
        else:
            print("nothing to commit — watermark and slack cache unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
