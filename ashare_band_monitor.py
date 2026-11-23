"""
Trend monitor for the A-share FOUR-BAND book (751 symbols).

WHAT THIS BOOK IS
-----------------
Every A-share name in the 1,660-name cnb pool that passes at least one of the
four band gates. A band is a SCORING clock: how much the price has to travel and
how many trading bars it gets to do it. Each symbol keeps the config it was
frozen with - the band only decides how that symbol's legs are judged.

    X   11% first crossed within  1..5  bars   gate >90%
    M   15% first crossed within  1..15 bars   gate >90%
    A   15% first crossed within  1..21 bars   gate >80%
    B   15% first crossed within 22..33 bars   gate >80%

The bands are NOT mutually exclusive (433 of the 947 monitored symbols pass more
than one). Every symbol is watched on the STRONGEST band it passes - X > M > A >
B - which is what band_profile.py records for it. A fast name is therefore never
judged on a slow clock, and a slow name is never failed for not being fast.

This file replaces the six single-criterion books that ran before 2026-11-17
(the three anywhere-15% A-share books, the one-month book, the 34-name US book
and the 11-name US one-month book). File map:

    ashare_band_monitor.py   ashare_band_strategy.py   state/ashare_band_state.json
    us_band_monitor.py       us_band_strategy.py       state/us_band_state.json

WHAT IT DOES
------------
Once per trading day after the Shanghai/Shenzhen close:
  1. downloads the forward-adjusted daily bars per symbol from Tencent,
  2. recomputes the frozen state path from scratch,
  3. finds state transitions on bars newer than that symbol's watermark,
  4. posts one Slack DM per transition - labelled on that symbol's band,
  5. advances the per-symbol watermark and commits the state file.

WHY THE PATH IS RECOMPUTED FROM SCRATCH
---------------------------------------
A frozen strategy is a pure causal function of the price history, so the whole
state path is rebuilt deterministically on every run. The monitor never has to
trust a stored position: if a run is missed - a holiday, an outage, a week off -
the path, and hence the start date and entry price of any open trend, is still
recovered exactly. Only the watermark persists, and it is kept PER SYMBOL so one
failing fetch cannot swallow another symbol's transition.

LABELLING
---------
A leg is judged by its best close inside the first `win` bars of the leg, where
`win` is that symbol's band window - not by where the position happened to exit:

    SUCCESS   the band's move happened inside the window, with the trade
    FAILURE   the band's move happened inside the window, against the trade
    PARTIAL   neither happened inside the window (the model held, the move
              did not come)

An X-band name is asked for 11% inside 5 bars; a B-band name is asked for 15%
inside 33. Both answers are shown on every message, so a PARTIAL on an X name
and a PARTIAL on a B name are not read as the same event.

DATA
----
Tencent fqkline, forward-adjusted (qfq), paginated backwards from today to
HISTORY_START, with three fallback hosts because the WAF intermittently answers
every request with its 501 page. The same-day bar is trimmed until the 15:00
CST close has passed, so no watermark is ever parked on an unclosed bar.

SLACK - DIRECT MESSAGE
----------------------
A webhook cannot DM, so this uses a bot token:
    users.lookupByEmail -> conversations.open -> chat.postMessage
Secrets: SLACK_BOT_TOKEN, SLACK_USER (shared with the other jobs).

USAGE
-----
  python ashare_band_monitor.py                   # normal run
  python ashare_band_monitor.py --dry-run         # print the messages, post nothing
  python ashare_band_monitor.py --backfill 60     # report transitions in the last 60 bars
  python ashare_band_monitor.py --snapshot        # one DM summarising every symbol
  python ashare_band_monitor.py --seed            # set watermarks, post nothing
  python ashare_band_monitor.py --status          # print the current state of every symbol
  python ashare_band_monitor.py --symbols SH600103 SZ000002   # subset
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
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ashare_band_strategy as strategy  # noqa: E402
import earnings                          # noqa: E402
import band_profile                      # noqa: E402
from band_lines import expected_end_text, target_price_line  # noqa: E402
import ctx                               # noqa: E402

_MKT = None


def needs_ctx(sym: str) -> bool:
    """True when the frozen config scores a context term (needs the index frame)."""
    return (strategy.FROZEN.get(sym) or {}).get("family") == "context"


def market_frame():
    """SH000300/SZ399006/SH000852/CNVIX frame, fetched once, only if needed.

    CNVIX is derived from the CSI 300 closes with the research formula, so the
    A-share book never touches a US index - a US close on date D is hours after
    the Shanghai close on date D and would be future information here.
    """
    global _MKT
    if _MKT is None:
        print("[ctx] loading CSI300 / ChiNext / CSI1000 / CNVIX for the "
              "context symbols", file=sys.stderr)
        _MKT = ctx.cn_frame(fetch)
        print(f"[ctx] {len(_MKT)} index dates, "
              f"{_MKT['date'].iloc[0]} -> {_MKT['date'].iloc[-1]}",
              file=sys.stderr)
    return _MKT

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(HERE, "state", "ashare_band_state.json")
TOKEN_ENV = "SLACK_BOT_TOKEN"
USER_ENV = "SLACK_USER"
DEFAULT_SLACK_USER = "rayhewei@gmail.com"
MIN_BARS = int(os.environ.get("MONITOR_MIN_BARS", "300"))
SLACK_API = "https://slack.com/api/"
BOOK = "A股·四档 A-SHARE FOUR-BAND"

# Fallback clock when a symbol is missing from band_profile (should not happen:
# the roster and the profile are generated from the same CSV). A band is never
# invented - A (15% / 21 bars) is the tightest of the four that the old standard
# already used.
DEFAULT_BAND = ("A", 0.15, 21)


def band_of(sym: str):
    """(band, threshold, window) - the clock this symbol's legs are judged on."""
    p = band_profile.get(sym)
    if not p or "band" not in p:
        return DEFAULT_BAND
    return (p["band"], float(p["thr"]), int(p["win"]))

# Where the rebuilt history must start, to reproduce the verified path exactly.
HISTORY_START = os.environ.get("CN_HISTORY_START", "2021-09-30")

# Tencent starts serving a same-day bar long BEFORE the 15:00 CST close (a
# pre-open or intraday snapshot with a real-looking OHLCV, not a zero-volume
# placeholder). Its close is not final. If the monitor scores that bar and
# parks its watermark on it, the real closing bar is never scanned on the next
# run (`after_date` skips it) and that day's transitions are silently lost.
# On 2026-11-19 a pre-open run seeded 338 watermarks onto the unclosed
# 2026-11-19 bar and even posted 2 DMs scored on intraday prices. So the feed
# is trimmed by wall-clock time before anything else sees it:
#   * a bar dated AFTER today (CST) is never trusted, and
#   * a bar dated TODAY is dropped until 15:00 CST close + 30 min of slack for
#     the feed to settle (a slightly late real bar is harmless - it is simply
#     picked up on the next run; a premature one causes a permanent miss).
CN_TZ = timezone(timedelta(hours=8))          # Shanghai/Shenzhen, no DST
CN_CLOSE_MIN = 15 * 60 + 30                   # 15:30 CST
PAGE_SIZE = 640
MAX_PAGES = 10

# The Tencent WAF intermittently answers every `fqkline` request with its 501
# page. The host that last answered is remembered, so a blocked host costs one
# request, not one per page.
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


def _drop_unclosed_bar(df: pd.DataFrame, now=None) -> pd.DataFrame:
    """Drop bars that are not final yet (see CN_CLOSE_MIN above).

    `now` is an optional datetime, injectable so this rule is unit-testable at
    any wall-clock time. A UTC-aware datetime is converted to Beijing time; a
    naive one is interpreted as Beijing time. Dates are ISO ``YYYY-MM-DD``
    strings, so lexicographic comparison is chronological.
    """
    if now is None:
        now = datetime.now(CN_TZ)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=CN_TZ)
    else:
        now = now.astimezone(CN_TZ)
    today = now.strftime("%Y-%m-%d")
    closed = (now.hour * 60 + now.minute) >= CN_CLOSE_MIN

    def keep(d: str) -> bool:
        if d > today:                       # future-dated bar: never trust
            return False
        if d == today and not closed:       # today's bar before the close
            return False
        return True

    mask = df["date"].map(keep)
    if bool(mask.all()):
        return df
    return df.loc[mask].reset_index(drop=True)


def fetch(sym: str, now=None) -> pd.DataFrame:
    """Full forward-adjusted daily history up to the last CLOSED bar.

    `now` is forwarded to _drop_unclosed_bar() for tests; production leaves it
    None (real Beijing wall clock). ctx.cn_frame(fetch) calls us positionally
    with just the symbol, which stays valid.
    """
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
    # Trim the not-yet-final same-day bar BEFORE any scoring, watermark or
    # context frame sees it. ctx.cn_frame() calls this same fetch(), so the
    # index calendar and the per-symbol calendars stay aligned.
    return _drop_unclosed_bar(df.reset_index(drop=True), now)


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
# band labelling
# ---------------------------------------------------------------------------
def leg_stats(close: np.ndarray, s: int, t: int, sign: int,
              thr: float, win: int) -> dict:
    """Best/worst signed close move inside the first `win` bars of the leg.

    `thr` and `win` come from the symbol's watch band, so the same price path can
    be a SUCCESS for an X-band name (11% in 5 bars) and a PARTIAL for a B-band
    name (15% in 33 bars). That asymmetry is the whole point of the bands.
    """
    end = min(t, s + win)
    seg = close[s:end + 1]
    entry = float(close[s])
    signed = (seg / entry - 1.0) * sign
    best = float(np.nanmax(signed))
    worst = float(np.nanmin(signed))
    if best >= thr:
        label = "SUCCESS"
    elif -worst >= thr:
        label = "FAILURE"
    else:
        label = "PARTIAL"
    return {"mfe": best, "mae": worst, "label": label,
            "bars_to_move": int(next((i for i, v in enumerate(signed)
                                      if v >= thr), -1)),
            "window_bars": int(end - s)}


def find_events(df: pd.DataFrame, state: np.ndarray, after_date: str | None,
                backfill: int | None = None, clock=DEFAULT_BAND):
    """Transitions on bars strictly after `after_date` (or in the last N bars)."""
    band, thr, win = clock
    dates = df["date"].tolist()
    close = df["close"].to_numpy(float)
    n = len(df)

    if backfill is not None:
        lo = max(1, n - backfill)
    elif after_date:
        lo = next((i for i, d in enumerate(dates) if d > after_date), n)
        lo = max(1, lo)
    else:
        # First run (no watermark yet): do NOT silently swallow the newest bar.
        # `lo = n` used to skip the very bar that carries the current trend
        # transition (the US book lost TWLO's 2026-11-17 BEARISH START this
        # way). Examining the final bar exactly once is safe: the watermark is
        # still advanced to that same bar, so the next run scans only newer
        # bars and the event cannot be posted twice.
        lo = max(1, n - 1)      # first run: score the final bar, then set watermark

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
            band, thr, win = clock
            ev = dict(kind="START" if started else "END", direction=word, sign=sign,
                      date=dates[t], start_date=dates[s],
                      entry_px=entry_px, exit_px=exit_px,
                      move_pct=signed * 100.0, bars=int(t - s),
                      band=band, thr=thr, win=win,
                      **leg_stats(close, s, t, sign, thr, win))
            ev["mfe_pct"] = ev.pop("mfe") * 100.0
            ev["mae_pct"] = ev.pop("mae") * 100.0
            (opens if started else closes).append(ev)
        # a leg must close before the next one opens - report ENDS first
        events.extend(closes + opens)
    return events


def label(sym: str) -> str:
    nm = strategy.NAMES.get(sym, "")
    return f"{nm} {sym}".strip() if nm else sym


CN_DIR = {1: "多头 BULLISH", -1: "空头 BEARISH", 0: "中性 NEUTRAL"}


# ---------------------------------------------------------------------------
# Slack
# ---------------------------------------------------------------------------
CATEGORIES = (
    ("X", "11% ≤5天/5d"),
    ("M", "15% ≤15天/15d"),
    ("A", "15% ≤21天/21d"),
    ("B", "15% 22–33天/22–33d"),
)


def fast_slow_lines(sym: str, e: dict) -> str:
    """交易天数 + 成功率 —— 每条告警都必须带的两项。

    交易天数写两遍，因为回答的是两个问题：
      * 本腿 this leg —— 这条腿到现在实际走了几根（START 是第 1 根，END 是全长）
      * 历史 history  —— 这只票走出 ±15% / ±11% 通常要几根（全历史真值腿中位数）
    成功率按档配对计时：X 档 = 11% 在 5 根内，M 档 = 15% 在 15 根内，
    A 档 = 15% 在 21 根内，B 档 = 22–33 根；慢票不用快钟计时，免得结构性归零。
    带 ★ 的是这只票的观察档（最强合格档），本腿就是按它计时的。
    破折号表示该档还没有 OOS 样本。
    """
    p = band_profile.get(sym)
    if not p:
        return ""
    days = f"本腿第 {int(e['bars']) + 1} 根 / day {int(e['bars']) + 1} of this leg"
    if p.get("med15"):
        days += (f" · 历史中位 *{p['med15']} 根* 走出 15%（*{p['med11']} 根* 走出 11%）"
                 f" / median {p['med15']} bars to 15%, {p['med11']} to 11%")
    else:
        days += " · 无历史中位数 / no history median"
    watch = p.get("band")
    cats = []
    for key, lab in CATEGORIES:
        b = p["bands"].get(key)
        tag = "★" if key == watch else ""
        if not b or not b.get("n"):
            cats.append(f"{tag}{lab} —")
            continue
        mark = "✓" if b["pass"] else "✗"
        cats.append(f"{tag}{lab} {mark} *{b['s']}/{b['n']} = {b['rate'] * 100:.0f}%*")
    rate = " · ".join(cats)
    _med = p.get("med11") if watch == "X" else p.get("med15")
    etd = expected_end_text(e["start_date"], e["win"], _med,
                            e["kind"], e.get("date"), int(e.get("bars") or 0), watch)
    return (f"\n• 档位 Category: *{watch}* "
            f"（{e['thr'] * 100:.0f}% 在 {e['win']} 根内 / "
            f"{e['thr'] * 100:.0f}% within {e['win']} bars）\n"
            f"• 预期结束日 Expected trend end date: {etd}\n"
            f"• 交易天数 Trading days: {days}\n"
            f"• 成功率 Success rate（分档 OOS）: {rate}")


def render(sym: str, e: dict) -> dict:
    cfg = strategy.FROZEN[sym]
    arrow = "🔺" if e["sign"] == 1 else "🔻"
    zh = "多头" if e["sign"] == 1 else "空头"
    band, thr_pct, win = e["band"], e["thr"] * 100, e["win"]
    head = (f"{arrow} *[A股] {label(sym)} [{band}档] — {e['direction']} 趋势"
            f"{'启动 STARTED' if e['kind'] == 'START' else '结束 ENDED'}*  "
            f"_{BOOK} · {thr_pct:.0f}% in {win} bars_")

    if e["kind"] == "START":
        body = (f"• 标的 Symbol: *{label(sym)}*\n"
                f"• 趋势类型 Trend type: *{e['direction']}*（{zh}）\n"
                f"• 起始日 Start date: *{e['start_date']}*\n"
                f"• 入场价 Entry (close, 前复权): {e['entry_px']:.2f}\n"
                f"{target_price_line(e['entry_px'], e['thr'], e['sign'], band, win)}\n"
                f"• 观察 Watch: ±{thr_pct:.0f}% within *{win} trading bars* "
                f"of the start bar（{band} 档 / band {band}）")
    else:
        if e["label"] == "SUCCESS":
            verdict = (f"峰值 {e['mfe_pct']:+.1f}%，出现在窗口第 {e['bars_to_move']} 根 "
                       f"(≤{win}) → {thr_pct:.0f}% 在 {win} 根内成立 / YES")
        elif e["label"] == "FAILURE":
            verdict = (f"窗口内反向 {e['mae_pct']:+.1f}% → {thr_pct:.0f}% 反向 / AGAINST")
        else:
            verdict = (f"{win} 根内没有 ±{thr_pct:.0f}%（最佳 {e['mfe_pct']:+.1f}%）→ "
                       f"不达 {band} 档 / did NOT reach the {band} gate")
        body = (f"• 标的 Symbol: *{label(sym)}*\n"
                f"• 趋势类型 Trend type: *{e['direction']}*（{zh}）\n"
                f"• 区间 Span: {e['start_date']} → *{e['date']}*\n"
                f"• 价格 Entry {e['entry_px']:.2f} → Exit {e['exit_px']:.2f}"
                f"（{e['move_pct']:+.2f}% / {e['bars']} 根）\n"
                f"• 分档检验 Band test ({band}): {verdict}")

    body += fast_slow_lines(sym, e)

    note = (f"• 口径 Criterion: *{thr_pct:.0f}% 价格变动 / price change in {win} "
            f"trading bars*（{band} 档：这只票最強的合格档 / strongest gate it "
            f"passes）— 不是单一固定窗口 / not a single fixed window")
    if earnings.enabled():
        note += ("\n• 财报静默 Earnings blackout: 财报披露日不新开仓，次日 T+1 恢复 / "
                 "no new entry on the bar that prices a disclosure, entry resumes "
                 "at T+1；老仓不强制平仓 / open positions are NOT force-closed；"
                 "跨财报的变动照样算 / a move spanning earnings still counts")
    model = f"• 模型 Model: `{cfg['spec']}` · tier {cfg.get('tier', '-')} · mx-freeze-v1"
    return {"text": f"{head}\n{body}\n{note}\n{model}"}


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
               "User-Agent": "ashare-band-monitor/1.0"}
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
        # permanent (bad token, missing scope) - fail loudly rather than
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
                since=df["date"].iloc[j], held=int(len(s) - 1 - j),
                band=band_of(sym)[0])


def snapshot_text(rows: list[dict], data_date: str) -> str:
    """One DM summarising what every symbol is doing right now.

    751 symbols do not fit in one Slack message, so the neutral list is dropped
    first and the remainder is truncated at the line boundary: a snapshot is a
    starting point, `--status` is the full table.
    """
    bull = [r for r in rows if r["state"] == 1]
    bear = [r for r in rows if r["state"] == -1]
    flat = [r for r in rows if r["state"] == 0]
    cnt = {}
    for r in rows:
        b = r.get("band", "?")
        cnt[b] = cnt.get(b, 0) + 1
    head = [f"🇨🇳 *A股·四档监控启动快照 / A-share four-band snapshot* — "
            f"data date *{data_date}*",
            f"{len(rows)} symbols monitored · "
            f"{len(bull)} 多头 bullish · {len(bear)} 空头 bearish · "
            f"{len(flat)} 中性 neutral",
            "分档 bands: " + " · ".join(f"{k} {cnt[k]}" for k in sorted(cnt)), ""]

    def section(title: str, grp: list) -> list:
        out = [f"*{title}*"]
        for r in sorted(grp, key=lambda x: x["sym"]):
            out.append(f"• {label(r['sym'])} [{r.get('band', '?')}]  "
                       f"since {r['since']} ({r['held']} bars)  "
                       f"`{strategy.FROZEN[r['sym']]['spec']}`")
        out.append("")
        return out

    foot = [f"_口径：四档（X 11%/5根、M 15%/15根、A 15%/21根、B 15%/22–33根），"
            f"每只按它最强的合格档计时。之后只推送状态变化，每次启动/结束一条 DM。_\n"
            f"_Criterion: four bands, each symbol judged on the strongest gate it "
            f"passes. Only state CHANGES are pushed from now on._"]

    groups = [("多头 BULLISH", bull), ("空头 BEARISH", bear),
              ("中性 NEUTRAL", flat)]
    # small books can list everything; a 751-name book cannot, so it saves the
    # neutral list for last (and usually drops it)
    order = (True, False) if len(rows) <= 200 else (False, True)
    for keep_neutral in order:
        use = [g for g in groups if keep_neutral or g[1] is not flat]
        body = []
        for title, grp in use:
            if grp:
                body += section(title, grp)
        text = "\n".join(head + body + foot)
        if len(text) <= 34000:
            return text

    body = []
    for title, grp in (("多头 BULLISH", bull), ("空头 BEARISH", bear)):
        if grp:
            body += section(title, grp)
    text = "\n".join(head + body + foot)
    cut = text[:33500]
    cut = cut[:cut.rfind("\n")]
    return cut + f"\n… truncated, {len(rows)} symbols in total - run --status for the full table"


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
    ap.add_argument("--symbols", nargs="*", default=None)
    ap.add_argument("--earn-days", type=int, default=15,
                    help="how far back to pull scheduled disclosure dates "
                         "(only bars inside this window can be blocked)")
    a = ap.parse_args()

    syms = a.symbols or strategy.SYMBOLS
    st = load_state()
    token = os.environ.get(TOKEN_ENV, "").strip()
    user_ref = (os.environ.get(USER_ENV, "").strip() or DEFAULT_SLACK_USER)

    data = {}                       # sym -> (df, state)
    rel = {}
    if earnings.enabled():
        try:
            rel = earnings.releases("cn", days=a.earn_days)
            print(f"[earnings] {len(rel)} tickers with a scheduled disclosure "
                  f"in the last {a.earn_days} days")
        except Exception as e:                            # noqa: BLE001
            print(f"[earnings] release feed failed ({str(e)[:90]}) - "
                  f"running WITHOUT the blackout", file=sys.stderr)
            rel = {}
    n_blocked = 0
    for sym in syms:
        try:
            df = fetch(sym)
        except Exception as e:                            # noqa: BLE001
            print(f"{sym}: FETCH FAILED {e}")
            continue
        if len(df) < MIN_BARS:
            print(f"{sym}: only {len(df)} bars returned (need {MIN_BARS}) - "
                  f"ignoring this fetch")
            continue
        path = strategy.build_state(
            df, sym, market_frame() if needs_ctx(sym) else None)
        path_b = earnings.apply_blackout(path, df["date"].tolist(), rel.get(sym, []))
        n_blocked += sum(1 for x, y in zip(path, path_b) if int(x) != int(y))
        data[sym] = (df, np.asarray(path_b, dtype=path.dtype))
    if rel:
        print(f"[earnings] blackout deferred {n_blocked} bar(s) of state")

    if not data:
        print("!! no symbol could be fetched - nothing to do", file=sys.stderr)
        return 1

    if a.status:
        for sym, (df, s) in data.items():
            c = current(sym, df, s)
            print(f"{sym:9s} {label(sym):16s} {c['date']}  {CN_DIR[c['state']]:16s}"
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
        print(f"!! {TOKEN_ENV} is not set - nothing will be posted. "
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

    print(f"[{BOOK}] watermarks: " +
          (", ".join(f"{k}={wm.get(k)}" for k in syms) or "none"))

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
                          backfill=a.backfill, clock=band_of(sym))
        print(f"{sym:9s} bars={len(df):5d} last={df['date'].iloc[-1]} "
              f"band={band_of(sym)[0]} state={int(s[-1]):+d} events={len(evs)}")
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
                if wm.get(sym) is None:
                    # A failed first run must not leave an empty watermark: the
                    # next pass would score only the NEW final bar and lose this
                    # one's transition forever. Park at the penultimate bar so
                    # the same final bar is re-examined (and retried) next run.
                    wm[sym] = str(df["date"].iloc[-2])
                    advanced = True
                print(f"  !! {sym}: one or more posts failed - watermark held at "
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
            print("nothing to commit - watermark and slack cache unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
