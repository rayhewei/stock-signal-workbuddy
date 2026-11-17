"""
A-share INTRADAY trend alert — all 751 symbols of the four-band book
(ashare_band_strategy.py).

WHAT THIS IS
------------
The four daily jobs in this repository wait for the closing print, because that is
the only price at which a daily-bar state machine has a well-defined answer: the
entry/exit price of a leg is the close of the bar on which it starts/ends, and
that number does not exist until 15:00 CST. This job deliberately breaks that rule
by looking at the bar the exchange is still building, and it must therefore be
understood as a HEADS-UP, not a signal:

    it answers "if the session ended right now, would the frozen strategy
     print a new state?" — and nothing more.

The authoritative signal remains the post-close job. Everything here is labelled
as unconfirmed, and this job NEVER touches another job's watermark.

HOW "NEW TREND" IS DEFINED
--------------------------
For each symbol, download the forward-adjusted daily series from Tencent. During
the session the endpoint returns today's still-building bar as the last row, which
we call PROVISIONAL. Then:

    base state  = build_state(history WITHOUT today's row)      <- completed bars
    live state  = build_state(history WITH today's row)         <- provisional

A transition is reported iff live state != base state. That is exactly "today
would have produced a state change". Nothing else fires.

WHY IT IS SAFE NEXT TO THE DAILY JOBS
-------------------------------------
* Read-only reuse of the frozen four-band strategy module. Its SYMBOLS, FROZEN
  specs and build_state are imported; no file it owns is written.
* Its own state file, state/ashare_intraday_state.json, own concurrency group,
  own workflow. `asserted` records one entry per (symbol, trading date, state) so
  a day is alerted at most once per symbol no matter how many times the job runs.
* No history is stored locally; every run rebuilds from HISTORY_START, so the
  path is identical to the one that was verified offline.

THE TIMING PROBLEM (measured, not assumed)
------------------------------------------
Action: `src/_gap_crondelay.py` was run against this repository's run history.
Scheduled workflows here are reliably late: the single-slot US job (23:00 UTC)
landed +131..+185 min late on every one of the last eight weekdays. A naive
`cron: 30 4` (12:30 CST) would therefore fire at 14:30-17:30 CST — i.e. after the
close — and would quietly become a second post-close job, reporting "intraday"
alerts computed from a final bar. Three things prevent that:

  1. Slots are set EARLY (nominal 09:30 and 11:30 CST) so that the delay lands
     the run somewhere inside the trading interval.
  2. The job refuses to alert outside 11:30-15:00 CST (SAMPLE_WINDOW). A run
     that lands inside the window sleeps towards 14:00 CST - one hour before
     the close, where the owner asked for the intraday DM - capped by
     INTRADAY_MAX_SLEEP_MIN
     (default 90) so a run that arrives far too early samples immediately rather
     than burning an hour of runner time. After 15:00 CST it does nothing at all.
  3. Every message carries the actual sample time in CST.

The DAILY SCOPE (the trade-off worth knowing)
---------------------------------------------
Because the delay is heavy-tailed (up to ~8h observed), no pure-cron scheme hits
12:30 CST with certainty. On a day when every slot lands after the close there
will be no intraday alert — degraded, not wrong: the post-close jobs still cover
it. If a guaranteed 12:30 is required, trigger this workflow with
`workflow_dispatch` (the REST/UI trigger is immediate, unlike `schedule`), e.g.
from an external free cron; nothing in this file needs to change.

USAGE
-----
  python ashare_intraday_alert.py                 # normal run, posts to Slack
  python ashare_intraday_alert.py --dry-run       # print the DMs, post nothing
  python ashare_intraday_alert.py --status        # per-symbol base/live state
  python ashare_intraday_alert.py --any-time      # ignore the trading window (testing)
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
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ashare_band_strategy as s1   # noqa: E402
import band_profile                  # noqa: E402
import band_lines                    # noqa: E402
import ctx                           # noqa: E402

_MKT = None

STATE_PATH = os.path.join(HERE, "state", "ashare_intraday_state.json")
TOKEN_ENV = "SLACK_BOT_TOKEN"
USER_ENV = "SLACK_USER"
DEFAULT_SLACK_USER = "rayhewei@gmail.com"
MOVE_THRESHOLD = 0.15
SLACK_API = "https://slack.com/api/"

HISTORY_START = os.environ.get("CN_HISTORY_START", "2021-09-30")
PAGE_SIZE = 640
MAX_PAGES = 10
WORKERS = int(os.environ.get("INTRADAY_WORKERS", "6"))
MAX_SLEEP_MIN = float(os.environ.get("INTRADAY_MAX_SLEEP_MIN", "90"))

CN_TZ = timezone(timedelta(hours=8))

# Same sticky-host trick the daily monitors use: Tencent's WAF intermittently
# answers every fqkline request with its 501 page on one host.
HOSTS = ["https://ifzq.gtimg.cn", "https://web.ifzq.gtimg.cn",
         "https://proxy.finance.qq.com/ifzqgtimg"]
_HOST_CUR = [0]

HTTP_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"),
    "Referer": "https://gu.qq.com/",
    "Accept": "application/json",
}

PERMANENT_ERRORS = {
    "invalid_auth", "not_authed", "account_inactive", "token_revoked",
    "no_permission", "missing_scope", "user_not_found", "channel_not_found",
    "is_archived", "cannot_dm_bot", "cannot_dm_self", "user_disabled",
    "invalid_email", "not_in_channel", "ekm_access_denied",
}

# (module, batch tag) for every deployed A-share symbol
BATCHES = ((s1, "cnb"),)


def band_thr(sym: str) -> float:
    """The move threshold of the symbol's watch band (11% for X, else 15%)."""
    p = band_profile.get(sym)
    return float(p["thr"]) if p else MOVE_THRESHOLD


# ---------------------------------------------------------------------------
# A-share session clock
# ---------------------------------------------------------------------------
def now_cn() -> datetime:
    return datetime.now(timezone.utc).astimezone(CN_TZ)


def today_cn() -> str:
    return now_cn().strftime("%Y-%m-%d")


def in_sample_window(t) -> bool:
    """
    True while the exchange has printed a morning session that has not yet been
    superseded by the close.

    Lower bound 11:30: the morning session is over, so the provisional bar holds
    a meaningful price. Upper bound 15:00: once the close has printed we must
    not claim to be intraday — the post-close jobs own that print.
    """
    mins = t.hour * 60 + t.minute
    return 11 * 60 + 30 <= mins < 15 * 60


# One hour before the 15:00 CST close — the owner asked for the intraday DM to
# arrive there, close enough to the bell that the tail cannot quietly reverse a
# long-standing morning picture, far enough that it is still actionable.
TARGET_HM = (14, 0)


def sleep_towards_target(target_hm=TARGET_HM, dry_run: bool = False) -> None:
    """Wait until ~14:00 CST so the sample is one hour before the close."""
    now = now_cn()
    target = now.replace(hour=target_hm[0], minute=target_hm[1],
                         second=0, microsecond=0)
    wait = (target - now).total_seconds()
    if wait <= 5:
        return
    if wait > MAX_SLEEP_MIN * 60:
        print(f"sampling now ({now:%H:%M} CST) — target would need "
              f"{wait/60:.0f} min, cap is {MAX_SLEEP_MIN:.0f}")
        return
    print(f"waiting {wait/60:.0f} min until {target:%H:%M} CST")
    if not dry_run:
        time.sleep(wait)


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------
def qsym(sym: str) -> str:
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
    q = qsym(sym)
    merged, end = {}, ""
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
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8-sig") as f:
            st = json.load(f)
    else:
        st = {}
    st.setdefault("asserted", {})
    st.setdefault("slack", {})
    st.setdefault("updated_utc", None)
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
def _needs_ctx(mod, sym: str) -> bool:
    """True when this symbol's frozen config scores a context term."""
    return (mod.FROZEN.get(sym) or {}).get("family") == "context"


def market_frame():
    """CSI300 / ChiNext / CSI1000 / CNVIX, fetched once per run if needed."""
    global _MKT
    if _MKT is None:
        _MKT = ctx.cn_frame(fetch)
    return _MKT


def states_for(mod, df: pd.DataFrame, sym: str):
    """(base_state, live_state, full_path_on_all_bars)."""
    path = mod.build_state(df, sym,
                           market_frame() if _needs_ctx(mod, sym) else None)
    return int(path[-2]), int(path[-1]), path


def make_events(df: pd.DataFrame, path: np.ndarray, base_state: int,
                live_state: int, sym: str = "") -> list:
    """Describe the change on the provisional bar, mirroring the daily jobs."""
    thr = band_thr(sym)
    if base_state == live_state:
        return []
    dates = df["date"].tolist()
    close = df["close"].to_numpy(float)
    t = len(df) - 1
    evs = []
    for sign, word in ((1, "BULLISH"), (-1, "BEARISH")):
        started = (base_state != sign and live_state == sign)
        ended = (base_state == sign and live_state != sign)
        if not (started or ended):
            continue
        if ended:
            s = t - 1
            while s > 0 and int(path[s - 1]) == sign:
                s -= 1
            entry_px, exit_px = float(close[s]), float(close[t])
            raw = exit_px / entry_px - 1.0
            signed = raw if sign == 1 else -raw
            label = ("SUCCESS" if signed >= thr else
                     "FAILURE" if -signed >= thr else "PARTIAL")
            evs.append(dict(kind="END", direction=word, sign=sign,
                            date=dates[t], start_date=dates[s],
                            entry_px=entry_px, exit_px=exit_px,
                            move_pct=signed * 100.0, label=label,
                            bars=int(t - s)))
        else:
            evs.append(dict(kind="START", direction=word, sign=sign,
                            date=dates[t], start_date=dates[t],
                            entry_px=float(close[t]), exit_px=float(close[t]),
                            move_pct=0.0, label="OPEN", bars=0))
    evs.sort(key=lambda e: 0 if e["kind"] == "END" else 1)   # closes first
    return evs


def flip_level(mod, df: pd.DataFrame, sym: str, want: int) -> tuple | None:
    """
    At which hypothetical price would today's alert disappear?

    Replaces TODAY's bar with a flat bar (O=H=L=C=P, volume unchanged) and
    rebuilds the path, scanning P outward from the live price. It answers a
    precise counterfactual — "had the whole session sat at P, would this signal
    still print?" — so the message says exactly that and nothing stronger. The
    real session will take a path the scan does not model.
    """
    base = float(df["close"].iloc[-1])
    vol = float(df["volume"].iloc[-1])
    if base <= 0:
        return None
    found = []

    def state_at(p: float) -> int:
        d2 = df.copy()
        idx = len(d2) - 1
        for col in ("open", "high", "low", "close"):
            d2.at[idx, col] = p
        return int(mod.build_state(d2, sym,
                                   market_frame() if _needs_ctx(mod, sym)
                                   else None)[-1])

    for direction in (1, -1):
        step = 0.005                            # 0.5% per step
        for k in range(1, 41):                  # up to 20% away
            p = base * (1.0 + direction * step * k)
            if p <= 0:
                break
            try:
                if state_at(p) == want:
                    found.append((abs(k * step), p, direction))
                    break
            except Exception:                       # noqa: BLE001
                break
    if not found:
        return None
    found.sort()
    return found[0][1], found[0][2]


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------
def label(sym: str) -> str:
    for mod, _ in BATCHES:
        nm = mod.NAMES.get(sym)
        if nm:
            return f"{nm} {sym}"
    return sym


CN_DIR = {1: "多头 BULLISH", -1: "空头 BEARISH", 0: "中性 NEUTRAL"}


def render(sym: str, e: dict, spec: str, sample_at: str, flip,
           prev_close: float | None = None) -> dict:
    arrow = "🔺" if e["sign"] == 1 else "🔻"
    head = (f"{arrow} *[A股盘中预警 · 未收盘] {label(sym)} — "
            f"{e['direction']} trend {'STARTED' if e['kind']=='START' else 'ENDED'}*")

    # how far today's provisional bar has moved off yesterday's confirmed close
    drift = ""
    if prev_close:
        drift = f"\n• 今日变动 vs 昨收: {(e['exit_px']/prev_close-1)*100:+.2f}%"

    if e["kind"] == "START":
        body = (f"• 标的 Symbol: *{label(sym)}*\n"
                f"• 趋势类型 Trend type: *{e['direction']}*（{'多头' if e['sign']==1 else '空头'}）\n"
                f"• 触发日 Trigger date: *{e['date']}*（今日，未收盘）\n"
                f"• 触发价 Price now (前复权): {e['entry_px']:.2f}{drift}")
    else:
        body = (f"• 标的 Symbol: *{label(sym)}*\n"
                f"• 趋势类型 Trend type: *{e['direction']}*（{'多头' if e['sign']==1 else '空头'}）\n"
                f"• 区间 Span: {e['start_date']} → *{e['date']}*（今日，未收盘）\n"
                f"• 价格 Entry {e['entry_px']:.2f} → Now {e['exit_px']:.2f}\n"
                f"• 涨跌 Move so far: {e['move_pct']:+.2f}% ({e['label']})\n"
                f"• 持仓 Bars held: {e['bars']}{drift}")

    lines = [head, body, band_lines.trend_context(sym, e),
             f"• 模型 Model: `{spec}`"]
    if flip is not None:
        px, direction = flip
        relation = "及以上" if direction > 0 else "及以下"
        lines.append(f"• 失效边界 Invalidation: 反算显示今日若收在 *{px:.2f}* "
                     f"{relation}（现价 {e['exit_px']:.2f}），该信号不成立")
    lines.append(f"• 采样时间 Sample: *{sample_at} CST* · 盘中快照（未收盘）")
    lines.append("_⚠️ 盘中未收盘，尾盘可能反复；**以收盘后每日作业的确认信号为准**。_")
    return {"text": "\n".join(lines)}


# ---------------------------------------------------------------------------
# Slack
# ---------------------------------------------------------------------------
class SlackError(Exception):
    def __init__(self, method: str, err: str):
        super().__init__(f"{method}: {err}")
        self.method, self.err = method, err


def slack_call(method: str, token: str, params=None, body=None, timeout=30):
    headers = {"Authorization": f"Bearer {token}",
               "User-Agent": "ashare-intraday-alert/1.0"}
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


def open_slack_channel(token: str, user_ref: str, cache: dict) -> str:
    try:
        if not cache.get("user_id"):
            ref = (user_ref or DEFAULT_SLACK_USER).strip()
            if re.fullmatch(r"[UW][A-Z0-9]{8,}", ref):
                cache["user_id"] = ref
            else:
                ok, j, err, perm = slack_call("users.lookupByEmail", token,
                                              params={"email": ref})
                if not ok:
                    raise SlackError("users.lookupByEmail", err) if perm else \
                        RuntimeError(f"users.lookupByEmail: {err}")
                cache["user_id"] = j["user"]["id"]
        if not cache.get("dm_channel"):
            ok, j, err, perm = slack_call("conversations.open", token,
                                          body={"users": cache["user_id"]})
            if not ok:
                raise SlackError("conversations.open", err) if perm else \
                    RuntimeError(f"conversations.open: {err}")
            cache["dm_channel"] = j["channel"]["id"]
        print(f"slack: DM -> user {cache['user_id']}, channel {cache['dm_channel']}")
        return cache["dm_channel"]
    except SlackError as e:
        print(f"!! slack setup failed permanently: {e}", file=sys.stderr)
        raise
    except Exception as e:                              # noqa: BLE001
        print(f"!! slack setup failed: {e}", file=sys.stderr)
        raise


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
# per-symbol work
# ---------------------------------------------------------------------------
def inspect(mod, tag: str, sym: str, today: str):
    """
    Returns a dict describing one symbol at this instant:
      {'sym','tag','spec','ok','skip','base','live','events','flip','px',...}
    """
    out = dict(sym=sym, tag=tag, ok=False, skip=None)
    try:
        spec = mod.FROZEN[sym]["spec"]
        df = fetch(sym)
    except Exception as e:                              # noqa: BLE001
        out["skip"] = f"fetch/spec failed: {str(e)[:60]}"
        return out
    if len(df) < 60:
        out["skip"] = "too few bars"
        return out
    out["spec"] = spec
    last_date = str(df["date"].iloc[-1])
    out["last_date"] = last_date
    out["px"] = float(df["close"].iloc[-1])
    out["prev_close"] = float(df["close"].iloc[-2]) if len(df) >= 2 else None
    if last_date != today:
        out["skip"] = "no provisional bar today"
        return out
    if float(df["volume"].iloc[-1]) <= 0:
        out["skip"] = "today's bar has no volume yet"
        return out
    try:
        base, live, path = states_for(mod, df, sym)
    except Exception as e:                              # noqa: BLE001
        out["skip"] = f"build_state failed: {str(e)[:60]}"
        return out
    out.update(ok=True, base=base, live=live,
               events=make_events(df, path, base, live, sym))
    if out["events"]:
        try:
            out["flip"] = flip_level(mod, df, sym, base)
        except Exception:                               # noqa: BLE001
            out["flip"] = None
    return out


def universe():
    for mod, tag in BATCHES:
        for sym in mod.SYMBOLS:
            yield mod, tag, sym


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="print, do not post")
    ap.add_argument("--status", action="store_true",
                    help="print base vs live state for every symbol")
    ap.add_argument("--any-time", action="store_true",
                    help="ignore the 11:30-15:00 CST window (testing only)")
    a = ap.parse_args()

    now, today = now_cn(), today_cn()
    print(f"now {now:%Y-%m-%d %H:%M:%S} CST   window={'ignored' if a.any_time else '11:30-15:00'}")

    if not a.any_time and not in_sample_window(now):
        msg = ("outside the intraday window — the close already happened or the "
               "morning session has not finished. Nothing to do; the post-close "
               "jobs remain authoritative.")
        print(msg)
        return 0

    if not a.any_time and a.status is False:
        sleep_towards_target(dry_run=a.dry_run)
        now = now_cn()
    if not a.any_time and not in_sample_window(now):
        print("drifted out of the window while waiting — nothing to do")
        return 0

    sample_at = f"{now:%Y-%m-%d %H:%M}"

    st = load_state()
    # Two slots are scheduled so that whichever one the (heavily delayed) GitHub
    # scheduler delivers inside the session does the work. If the other one turns
    # up minutes later it would scan all 751 symbols again for the same answer.
    prev = st.get("last_sample")
    if prev and prev.startswith(sample_at[:10]) and not a.status:
        try:
            gap = abs((datetime.strptime(sample_at, "%Y-%m-%d %H:%M") -
                       datetime.strptime(prev, "%Y-%m-%d %H:%M")).total_seconds())
        except ValueError:
            gap = 9999
        if gap < 15 * 60:
            print(f"already sampled at {prev} CST ({gap/60:.0f} min ago) — nothing to do")
            return 0

    print(f"sampling at {sample_at} CST")
    token = os.environ.get(TOKEN_ENV, "").strip()
    channel = None
    if not a.dry_run:
        if not token:
            print(f"!! {TOKEN_ENV} is not set", file=sys.stderr)
            return 2
        channel = open_slack_channel(token, os.environ.get(USER_ENV, ""), st["slack"])

    items = list(universe())
    results = []
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(inspect, mod, tag, sym, today): sym
                for mod, tag, sym in items}
        for k, fu in enumerate(as_completed(futs), 1):
            try:
                results.append(fu.result())
            except Exception as e:                      # noqa: BLE001
                results.append(dict(sym=futs[fu], tag="?", ok=False,
                                    skip=f"crashed: {str(e)[:60]}"))
            if k % 30 == 0:
                print(f"  {k}/{len(futs)}", flush=True)
    results.sort(key=lambda r: (r["tag"], r["sym"]))

    ok = [r for r in results if r.get("ok")]
    skipped = [r for r in results if not r.get("ok")]
    print(f"\nscanned {len(results)}: {len(ok)} with a live bar, "
          f"{len(skipped)} skipped")
    if skipped:
        reasons = {}
        for r in skipped:
            key = (r.get("skip") or "?").split(":")[0]
            reasons.setdefault(key, []).append(r["sym"])
        for k, v in sorted(reasons.items()):
            print(f"  skip {k}: {len(v)}" + (f" e.g. {v[:4]}" if len(v) <= 6 else ""))

    if a.status:
        print(f"\n{'symbol':<12}{'batch':<6}{'base':>6}{'live':>6}  change")
        for r in ok:
            ch = "" if r["base"] == r["live"] else \
                 f"<- {CN_DIR[r['base']]} -> {CN_DIR[r['live']]}"
            print(f"{r['sym']:<12}{r['tag']:<6}{r['base']:>+6d}{r['live']:>+6d}  {ch}")
        return 0

    alerts = []
    for r in ok:
        for e in r.get("events", []):
            key = f"{r['sym']}|{today}|{e['kind']}|{e['direction']}"
            if st["asserted"].get(key):
                print(f"  already alerted today: {key}")
                continue
            alerts.append((r, e, key))

    print(f"\n{len(alerts)} new intraday alert(s)")
    posted, failed = 0, 0
    for r, e, key in alerts:
        msg = render(r["sym"], e, r["spec"], sample_at, r.get("flip"),
                     r.get("prev_close"))
        print("-" * 66)
        print(msg["text"])
        if a.dry_run:
            print("(dry-run: not posted)")
            continue
        okp, err = post_dm(token, channel, msg["text"])
        if okp:
            posted += 1
            st["asserted"][key] = sample_at
        else:
            failed += 1
            print(f"  !! post failed: {err}")
        time.sleep(0.4)

    # keep the map small: nothing older than 30 days can matter
    if len(st["asserted"]) > 4000:
        st["asserted"] = {}

    st["last_sample"] = sample_at
    if not a.dry_run:
        save_state(st)
        print(f"\nposted {posted} DM(s), {failed} failed; state updated")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
