"""
US INTRADAY trend alert — all 196 symbols of the four-band book (us_band_strategy.py).

WHAT THIS IS
------------
The daily job in this repository waits for the closing print, because the entry
and exit price of a leg is the close of the bar on which it starts or ends, and
that number does not exist before 16:00 New York. This job deliberately breaks
that rule and samples an hour before the close — 15:00 ET, or one hour before an
early close, derived from the exchange session rather than hardcoded. So it must
be read as a HEADS-UP, not a signal:

    it answers "if the session ended right now, would the frozen strategy
     print a new state?" — and nothing more.

The authoritative signal is still the post-close trend-monitor job. Everything
here is labelled unconfirmed, and NOTHING is written back to the daily
watermark or to any other job's state file.

HOW "NEW TREND" IS DEFINED
--------------------------
    base = build_state(history WITHOUT today's still-forming bar)[-1]
    live = build_state(history WITH    today's still-forming bar)[-1]
    alert iff base != live

That predicate was validated offline before deployment — see src/_us_intraday_test.py:
5100 symbol-dates replayed against local history, 13 real transitions caught,
0 missed, 0 false positives.

HOW TODAY'S PROVISIONAL BAR IS BUILT
------------------------------------
Yahoo publishes the in-progress daily bar inconsistently: sometimes the day's
row is present in the daily series with real OHLC, sometimes it is only a null
placeholder. So the bar is assembled from whichever of two sources is sound,
in this order:

  1. the daily series row for today's session, if it is complete;
  2. otherwise the same day's 5-minute bars aggregated into one daily bar
     (open = first print, high/low = extremes so far, close = latest print,
      volume = sum).

Both come from the same adjustment basis; src/_us_probe.py verifies that by
reconstructing finished sessions from 5-minute bars and diffing them against the
daily series bar by bar. Unlike the A-share job this cannot use the close alone:
these models use high/low (ATR, ADX, structure blocks), so a synthetic bar needs
a plausible intraday range, not just a last price.

WHY IT IS SAFE NEXT TO THE DAILY JOB
------------------------------------
* us_band_strategy.py is imported read-only: SYMBOLS, FROZEN and build_state are
  reused as they were verified out of sample. No frozen definition is touched.
* Its own state file, state/us_intraday_state.json, own concurrency group, own
  workflow. `asserted` holds one key per (symbol, session, kind, direction), so
  a session alerts at most once per symbol even if the job runs several times.
* No history is cached. Every run rebuilds the whole path from HISTORY_START,
  exactly as the daily monitor does, so there is no way for a stored position to
  drift away from the strategy that was frozen.

THE TIMING PROBLEM (measured, not assumed)
-------------------------------------------
Scheduled workflows in this repository run consistently late. Measured with
src/_gap_crondelay.py, the single-slot daily job (cron 23:00 UTC) landed +131 to
+185 minutes late on every one of the last eight weekdays; the A-share jobs have
seen +244 minutes as a median. Taken literally `cron: 0 19` (15:00 EDT) would
fire between 17:11 and 22:05 UTC — after the 16:00 ET close — and would quietly
turn into a second post-close job issuing "intraday" alerts computed from the
final bar. That is worse than no alert at all. Three things prevent it:

  1. Both slots are set EARLY (nominal 15:00 and 16:30 UTC). One of them covers
     the usual +2..3h delay, the other covers the heavier tail, across both
     daylight and standard time.
  2. The script refuses to sample after the session it owns has ended, and
     sleeps towards "close minus one hour" if it arrives early, capped by
     INTRADAY_MAX_SLEEP_MIN (default 45) so an early runner samples rather than
     burning a long stretch of billable runner time.
  3. Every message states the exact time it was sampled.

Because the delay is heavy-tailed, no pure-cron scheme guarantees the 15:00 ET
sample. On a day when every slot lands after the close there is simply no
intraday alert — degraded, not wrong, because the post-close job still covers
it. A guaranteed 15:00 ET sample needs `workflow_dispatch` (the REST/UI trigger
is immediate, unlike `schedule`), driven from any external cron; nothing here
changes for that.

USAGE
-----
  python us_intraday_alert.py                     # normal run, posts to Slack
  python us_intraday_alert.py --dry-run           # print the DMs, post nothing
  python us_intraday_alert.py --status            # per-symbol base vs live state
  python us_intraday_alert.py --probe             # show how today's bar is built
  python us_intraday_alert.py --any-time          # ignore the window (testing)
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

import us_band_strategy as strategy  # noqa: E402
import band_profile                  # noqa: E402
import band_lines                    # noqa: E402
import ctx                          # noqa: E402

_MKT = None


def _needs_ctx(sym: str) -> bool:
    """True when this symbol's frozen config scores a context term."""
    return (strategy.FROZEN.get(sym) or {}).get("family") == "context"


def market_frame():
    """SPY / QQQ / IWM / ^VIX once per run, only when a context symbol needs it."""
    global _MKT
    if _MKT is None:
        def _daily(sym: str, rng: str = "5y") -> pd.DataFrame:
            rows = _rows(yahoo(sym, rng, "1d"))
            return pd.DataFrame({"date": [r["date"] for r in rows],
                                 "close": [r["close"] for r in rows]}).dropna()
        _MKT = ctx.us_frame(_daily)
    return _MKT


def build_path(df: pd.DataFrame, sym: str) -> np.ndarray:
    return strategy.build_state(df, sym,
                                market_frame() if _needs_ctx(sym) else None)

STATE_PATH = os.path.join(HERE, "state", "us_intraday_state.json")
TOKEN_ENV = "SLACK_BOT_TOKEN"
USER_ENV = "SLACK_USER"
DEFAULT_SLACK_USER = "rayhewei@gmail.com"
SLACK_API = "https://slack.com/api/"
MOVE_THRESHOLD = 0.15
# The slow gates in these models look back 200-250 bars. Below that the path is
# not the one that was verified out of sample, so such a fetch is ignored rather
# than scored. Same guard as the daily job acquired for the same reason: Yahoo
# started answering ATYR with two bars.
MIN_BARS = int(os.environ.get("US_INTRADAY_MIN_BARS", "250"))

WORKERS = int(os.environ.get("US_INTRADAY_WORKERS", "6"))
# Longest wait towards the target we are willing to pay for, in runner minutes.
MAX_SLEEP_MIN = float(os.environ.get("US_INTRADAY_MAX_SLEEP_MIN", "30"))
# How long before the close we want the sample taken.
LEAD_MIN = float(os.environ.get("US_INTRADAY_LEAD_MIN", "60"))

HTTP_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"),
    "Accept": "application/json",
}

PERMANENT_ERRORS = {
    "invalid_auth", "not_authed", "account_inactive", "token_revoked",
    "no_permission", "missing_scope", "user_not_found", "channel_not_found",
    "is_archived", "cannot_dm_bot", "cannot_dm_self", "user_disabled",
    "invalid_email", "not_in_channel", "ekm_access_denied",
}

DIR_WORD = {1: "BULLISH", -1: "BEARISH", 0: "NEUTRAL"}


# ---------------------------------------------------------------------------
# New York clock — zoneinfo where available, otherwise the US rule inline.
# The runner has tzdata; this fallback only matters if it ever does not.
# ---------------------------------------------------------------------------
def _nth_sunday(year: int, month: int, nth: int) -> datetime:
    d = datetime(year, month, 1)
    first = d + timedelta(days=(6 - d.weekday()) % 7)
    return first + timedelta(weeks=nth - 1)


def _dst_active(utc_naive: datetime) -> bool:
    year = utc_naive.year
    start = _nth_sunday(year, 3, 2) + timedelta(hours=7)     # 02:00 EST
    end = _nth_sunday(year, 11, 1) + timedelta(hours=6)      # 02:00 EDT
    return start <= utc_naive < end


try:                                            # pragma: no cover
    from zoneinfo import ZoneInfo
    NY = ZoneInfo("America/New_York")
except Exception:                               # noqa: BLE001  pragma: no cover
    class _NY(timezone.__class__):              # minimal Eastern tzinfo
        def utcoffset(self, dt):
            wall = dt.replace(tzinfo=None) if dt is not None else \
                datetime.now(timezone.utc)
            for off in (timedelta(hours=-5), timedelta(hours=-4)):
                cand = wall - off
                if _dst_active(cand) == (off == timedelta(hours=-4)):
                    return off
            return timedelta(hours=-4)

        def dst(self, dt):
            return timedelta(hours=1) if self.utcoffset(dt) == timedelta(hours=-4) \
                else timedelta(0)

        def tzname(self, dt):
            return "EDT" if self.utcoffset(dt) == timedelta(hours=-4) else "EST"

    NY = _NY()


def now_ny() -> datetime:
    return datetime.now(timezone.utc).astimezone(NY)


def ny_date() -> str:
    return now_ny().strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Yahoo
# ---------------------------------------------------------------------------
def yahoo(sym: str, rng: str, interval: str, tries: int = 4) -> dict:
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?range={rng}&interval={interval}&includeAdjustedClose=true"
           f"&events=div%2Csplit")
    last = None
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers=HTTP_HEADERS)
            with urllib.request.urlopen(req, timeout=45) as r:
                payload = json.loads(r.read().decode("utf-8"))
            return payload["chart"]["result"][0]
        except Exception as e:                              # noqa: BLE001
            last = e
            time.sleep(1.5 * (a + 1))
    raise RuntimeError(f"yahoo {sym} {rng}/{interval}: {last}")


def _rows(res: dict) -> list[dict]:
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(ts):
        d = datetime.fromtimestamp(t, tz=timezone.utc).astimezone(NY)
        out.append({
            "date": d.strftime("%Y-%m-%d"),
            "open": q["open"][i], "high": q["high"][i],
            "low": q["low"][i], "close": q["close"][i],
            "volume": q["volume"][i],
            "complete": q["close"][i] is not None and q["open"][i] is not None,
        })
    return out


def session_from_meta(meta: dict) -> tuple[str, datetime | None, datetime | None]:
    """
    (session date, regular open UTC, regular close UTC) for whatever session the
    quote refers to. Empty when the payload carries no trading period.
    """
    per = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    if per.get("start") and per.get("end"):
        start = datetime.fromtimestamp(per["start"], tz=timezone.utc)
        end = datetime.fromtimestamp(per["end"], tz=timezone.utc)
        return start.astimezone(NY).strftime("%Y-%m-%d"), start, end
    return "", None, None


def resolve_session(syms: list[str]) -> tuple[str, datetime | None, datetime, str]:
    """
    Today's session date, its regular open and close in UTC, and how we know.

    The close is taken from the exchange schedule rather than hardcoded, so an
    early close moves the sample with it. If the payload does not describe
    today's session we fall back to 16:00 ET, which is right on every normal day.
    """
    today = ny_date()
    now = now_ny()
    for sym in syms[:5]:
        try:
            meta = yahoo(sym, "1d", "1d").get("meta", {})
        except Exception:                               # noqa: BLE001
            continue
        sdate, start, end = session_from_meta(meta)
        if end is not None:
            if sdate == today:
                return today, start, end, f"exchange schedule via {sym}"
            # Yahoo is still describing the previous session; fall through to the
            # assumed close but keep scanning today, which decides on its own
            # whether there actually is a session: no prints, no provisional bar.
            return today, None, _assumed_close(now), \
                f"Yahoo reports {sdate}, not {today} (assumed close)"
        break
    return today, None, _assumed_close(now), "assumed 16:00 ET"


def _assumed_close(now: datetime) -> datetime:
    return now.replace(hour=16, minute=0, second=0, microsecond=0) \
              .astimezone(timezone.utc)


def aggregate_5m(sym: str, session_date: str) -> dict | None:
    """Collapse today's 5-minute prints into one daily bar."""
    res = yahoo(sym, "1d", "5m")
    buckets = {}
    for r in _rows(res):
        if r["date"] != session_date:
            continue
        if r["close"] is None:
            continue
        b = buckets.setdefault(
            r["date"], dict(open=None, high=None, low=None, close=None,
                            volume=0.0, n=0))
        for col in ("open", "high", "low", "close"):
            v = r[col]
            if v is None:
                continue
            if col == "open" and b["open"] is None:
                b["open"] = v
            if col == "high":
                b["high"] = v if b["high"] is None else max(b["high"], v)
            if col == "low":
                b["low"] = v if b["low"] is None else min(b["low"], v)
            if col == "close":
                b["close"] = v
        b["volume"] += float(r["volume"] or 0.0)
        b["n"] += 1
    b = buckets.get(session_date)
    if not b or b["close"] is None or b["n"] == 0:
        return None
    return b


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
# per-symbol work
# ---------------------------------------------------------------------------
def fetch_snapshot(sym: str, session_date: str) -> tuple[pd.DataFrame, str, dict]:
    """
    Completed daily history plus today's provisional bar, and where it came from.

    The daily row for an in-progress session is used when Yahoo has already
    filled it in; otherwise today's 5-minute prints are collapsed into one bar.
    Either way the completed history is the daily series minus today.
    """
    res = yahoo(sym, "5y", "1d")
    rows = _rows(res)
    hist, today_row = [], None
    for r in rows:
        if r["date"] == session_date:
            today_row = r
            continue
        hist.append(r)
    hist = [r for r in hist if r["close"] is not None]

    diag = {"daily_tail": rows[-1]["date"] if rows else None,
            "daily_has_today": today_row is not None,
            "daily_today_complete": bool(today_row and today_row["complete"])}
    source = "none"
    prov = None
    if today_row is not None and today_row["complete"] and \
            min(today_row["open"], today_row["high"], today_row["low"],
                today_row["close"]) > 0:
        prov = today_row
        source = "daily-row"
    if prov is None:
        try:
            agg = aggregate_5m(sym, session_date)
            diag["agg_5m"] = "empty" if agg is None else f"{agg['n']} bars"
        except Exception as e:                              # noqa: BLE001
            agg = None
            diag["agg_5m"] = f"failed: {str(e)[:60]}"
        if agg is None:
            return pd.DataFrame(hist), "none", diag
        prov = {"date": session_date, "open": agg["open"], "high": agg["high"],
                "low": agg["low"], "close": agg["close"],
                "volume": agg["volume"], "complete": True}
        source = "5m-agg"

    hist.append(prov)
    df = pd.DataFrame(hist)[["date", "open", "high", "low", "close", "volume"]]
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.reset_index(drop=True), source, diag


def inspect(sym: str, session_date: str) -> dict:
    out = dict(sym=sym, ok=False, skip=None)
    try:
        df, source, diag = fetch_snapshot(sym, session_date)
        out["diag"] = diag
    except Exception as e:                                  # noqa: BLE001
        out["skip"] = f"fetch failed: {str(e)[:70]}"
        return out
    diag["source"] = source
    diag["bars"] = len(df)
    out.update(diag=diag)
    if source == "none":
        out["skip"] = f"no provisional bar today ({diag})"
        return out
    if len(df) < MIN_BARS:
        out["skip"] = f"too few bars to score: {len(df)} of {MIN_BARS} ({diag})"
        return out
    if str(df["date"].iloc[-1]) != session_date:
        out["skip"] = f"provisional bar is not today's ({diag})"
        return out
    if float(df["volume"].iloc[-1] or 0) <= 0:
        out["skip"] = "today's bar has no prints yet"
        return out
    try:
        path = build_path(df, sym)
    except Exception as e:                                  # noqa: BLE001
        out["skip"] = f"build_state failed: {str(e)[:60]}"
        return out
    close = df["close"].to_numpy(float)
    base, live = int(path[-2]), int(path[-1])
    out.update(ok=True, source=source, spec=strategy.FROZEN[sym]["spec"],
               bars=len(df), base=base, live=live,
               px=float(close[-1]),
               prev_close=float(close[-2]) if len(close) >= 2 else None,
               events=make_events(df, path, base, live, sym))
    if out["events"]:
        try:
            out["flip"] = flip_level(df, sym, base)
        except Exception:                                   # noqa: BLE001
            out["flip"] = None
    return out


def band_thr(sym: str) -> float:
    """The move threshold of the symbol's watch band (11% for X, else 15%)."""
    p = band_profile.get(sym)
    return float(p["thr"]) if p else MOVE_THRESHOLD


def make_events(df: pd.DataFrame, path: np.ndarray, base: int, live: int,
                sym: str = "") -> list:
    """Describe the change on today's provisional bar, mirroring the daily job."""
    thr = band_thr(sym)
    if base == live:
        return []
    dates = df["date"].tolist()
    close = df["close"].to_numpy(float)
    t = len(df) - 1
    evs = []
    for sign, word in ((1, "BULLISH"), (-1, "BEARISH")):
        started = (base != sign and live == sign)
        ended = (base == sign and live != sign)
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
    evs.sort(key=lambda e: 0 if e["kind"] == "END" else 1)
    return evs


def flip_level(df: pd.DataFrame, sym: str, want: int) -> tuple | None:
    """
    At which hypothetical price would today's alert stop printing?

    Replaces TODAY's bar with a flat bar (O=H=L=C=P) and rebuilds the path,
    scanning P outward from the sampled price. That is a precise counterfactual
    — "had the whole session sat at P, would this still fire?" — and it is all
    the message claims. The real session will take some other path.
    """
    px = float(df["close"].iloc[-1])
    if px <= 0:
        return None
    found = []

    def state_at(p: float) -> int:
        probe = df.copy()
        idx = len(probe) - 1
        for col in ("open", "high", "low", "close"):
            probe.at[idx, col] = p
        return int(build_path(probe, sym)[-1])

    for direction in (1, -1):
        for k in range(1, 41):                      # 0.5% steps out to 20%
            p = px * (1.0 + direction * 0.005 * k)
            if p <= 0:
                break
            try:
                if state_at(p) == want:
                    found.append((abs(0.005 * k), p, direction))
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
def render(sym: str, e: dict, spec: str, sample_at: str, flip,
           prev_close: float | None, close_at: str) -> dict:
    arrow = "🔺" if e["sign"] == 1 else "🔻"
    head = (f"{arrow} *[US intraday alert · UNCONFIRMED] {sym} — "
            f"{e['direction']} trend {'STARTED' if e['kind']=='START' else 'ENDED'}*")

    drift = ""
    if prev_close:
        drift = (f"\n• Move vs last confirmed close: "
                 f"{(e['exit_px']/prev_close-1)*100:+.2f}%")

    if e["kind"] == "START":
        body = (f"• Symbol: *{sym}*\n"
                f"• Trend type: *{e['direction']}*\n"
                f"• Session: *{e['date']}* (still trading)\n"
                f"• Price now: {e['entry_px']:.2f}{drift}")
    else:
        body = (f"• Symbol: *{sym}*\n"
                f"• Trend type: *{e['direction']}*\n"
                f"• Span: {e['start_date']}  →  *{e['date']}* (still trading)\n"
                f"• Entry {e['entry_px']:.2f} → Now {e['exit_px']:.2f}\n"
                f"• Move so far: {e['move_pct']:+.2f}% ({e['label']})\n"
                f"• Bars held: {e['bars']}{drift}")
    body += "\n" + band_lines.trend_context(sym, e)

    lines = [head, body, f"• Model: `{spec}`"]
    if flip is not None:
        px, direction = flip
        relation = "or above" if direction > 0 else "or below"
        lines.append(f"• Invalidation: recomputing today at *{px:.2f}* "
                     f"{relation} (now {e['exit_px']:.2f}) makes this alert "
                     f"disappear")
    lines.append(f"• Sampled: *{sample_at} ET* — regular close {close_at} ET, "
                 f"target {LEAD_MIN:.0f} min before it")
    lines.append("_⚠️ Sampled before the close — the last hour can flip it back. "
                 "**The post-close job remains authoritative.**_")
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
               "User-Agent": "us-intraday-alert/1.0"}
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


def probe(syms: list[str], session_date: str) -> None:
    """
    Show exactly how today's bar is constructed, and verify the 5-minute route
    against sessions that are already finished — if reconstructing a closed day
    from its 5-minute prints differs from the daily series, the intraday route
    is not trustworthy.
    """
    print(f"session under test: {session_date}")
    _sd, _st, close_utc, note = resolve_session(syms)
    print(f"session from Yahoo: closes "
          f"{close_utc.astimezone(NY):%Y-%m-%d %H:%M} ET   [{note}]")
    for sym in syms[:3]:
        print(f"\n--- {sym} ---")
        try:
            res = yahoo(sym, "5y", "1d")
        except Exception as e:                          # noqa: BLE001
            print("  daily fetch failed:", str(e)[:120])
            continue
        rows = _rows(res)
        print("  daily series tail:")
        for r in rows[-3:]:
            print(f"    {r['date']} o={r['open']} h={r['high']} l={r['low']} "
                  f"c={r['close']} v={r['volume']} complete={r['complete']}")
        print(f"  daily series has today ({session_date}): "
              f"{any(r['date'] == session_date for r in rows)}")
        try:
            agg = aggregate_5m(sym, session_date)
        except Exception as e:                          # noqa: BLE001
            print("  5m fetch failed:", str(e)[:120])
            continue
        print("  5m aggregate for today:", agg)

        # cross-check: rebuild finished sessions from 5m and diff vs daily
        try:
            res5 = yahoo(sym, "5d", "5m")
        except Exception as e:                          # noqa: BLE001
            print("  5d/5m fetch failed:", str(e)[:120])
            continue
        buckets = {}
        for r in _rows(res5):
            if r["close"] is None:
                continue
            b = buckets.setdefault(r["date"], dict(open=None, high=None,
                                                   low=None, close=None,
                                                   volume=0.0))
            v_o, v_h, v_l, v_c = r["open"], r["high"], r["low"], r["close"]
            if v_o is not None and b["open"] is None:
                b["open"] = v_o
            if v_h is not None:
                b["high"] = v_h if b["high"] is None else max(b["high"], v_h)
            if v_l is not None:
                b["low"] = v_l if b["low"] is None else min(b["low"], v_l)
            if v_c is not None:
                b["close"] = v_c
            b["volume"] += float(r["volume"] or 0.0)
        daily = {r["date"]: r for r in rows if r["close"] is not None}
        worst = 0.0
        compared = 0
        for d in sorted(buckets):
            if d == session_date or d not in daily:
                continue
            a, s = buckets[d], daily[d]
            for col in ("open", "high", "low", "close"):
                den = abs(s[col]) or 1.0
                worst = max(worst, abs(a[col] - s[col]) / den)
            compared += 1
        print(f"  sessions cross-checked against finished daily bars: {compared}"
              f"   max relative difference: {worst:.3e}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="print, do not post")
    ap.add_argument("--status", action="store_true",
                    help="print base vs live state for every symbol")
    ap.add_argument("--probe", action="store_true",
                    help="show how today's provisional bar is built, and cross-check")
    ap.add_argument("--any-time", action="store_true",
                    help="ignore the sampling window (testing only)")
    ap.add_argument("--symbols", nargs="*", default=None)
    a = ap.parse_args()

    syms = a.symbols or list(strategy.SYMBOLS)
    now = now_ny()
    print(f"now {now:%Y-%m-%d %H:%M:%S} %Z   symbols={len(syms)}")

    session_date, open_utc, close_utc, note = resolve_session(syms)
    target = close_utc - timedelta(minutes=LEAD_MIN)
    close_ny = close_utc.astimezone(NY)
    target_ny = target.astimezone(NY)
    print(f"session {session_date}: closes {close_ny:%H:%M} ET, "
          f"target sample {target_ny:%H:%M} ET   [{note}]")

    if a.probe:
        probe(syms, session_date)
        return 0

    if not a.any_time:
        nowu = datetime.now(timezone.utc)
        if nowu >= close_utc:
            print(f"the {session_date} session is already closed "
                  f"({close_ny:%H:%M} ET) — refusing to sample after the fact; "
                  f"the post-close job owns this print")
            return 0
        if open_utc is not None and nowu < open_utc:
            print(f"before the open ({open_utc.astimezone(NY):%H:%M} ET) — "
                  f"nothing has printed yet, so there is nothing to sample")
            return 0
        wait = (target - nowu).total_seconds()
        if wait > 5:
            if wait > MAX_SLEEP_MIN * 60:
                print(f"too early: target {target_ny:%H:%M} ET is "
                      f"{wait/60:.0f} min away, cap is {MAX_SLEEP_MIN:.0f} — "
                      f"leaving it for the later slot")
                return 0
            print(f"waiting {wait/60:.0f} min until {target_ny:%H:%M} ET")
            if not a.dry_run:
                time.sleep(wait)
            nowu = datetime.now(timezone.utc)
            if nowu >= close_utc:
                print("drifted past the close while waiting — nothing to do")
                return 0
        now = nowu.astimezone(NY)

    sample_at = f"{now:%Y-%m-%d %H:%M}"
    close_at = f"{close_ny:%H:%M}"

    st = load_state()
    prev = st.get("last_sample")
    if prev and not a.status:
        try:
            gap = abs((datetime.strptime(sample_at, "%Y-%m-%d %H:%M") -
                       datetime.strptime(prev, "%Y-%m-%d %H:%M")).total_seconds())
        except ValueError:
            gap = 9999
        if gap < 15 * 60:
            print(f"already sampled at {prev} ET ({gap/60:.0f} min ago) — "
                  f"nothing to do")
            return 0

    token = os.environ.get(TOKEN_ENV, "").strip()
    channel = None
    if not a.dry_run:
        if not token:
            print(f"!! {TOKEN_ENV} is not set", file=sys.stderr)
            return 2
        channel = open_slack_channel(token, os.environ.get(USER_ENV, ""),
                                     st["slack"])

    print(f"sampling at {sample_at} ET")
    results = []
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(inspect, s, session_date): s for s in syms}
        for k, fu in enumerate(as_completed(futs), 1):
            try:
                results.append(fu.result())
            except Exception as e:                      # noqa: BLE001
                results.append(dict(sym=futs[fu], ok=False,
                                    skip=f"crashed: {str(e)[:60]}"))
            if k % 10 == 0:
                print(f"  {k}/{len(futs)}", flush=True)
    results.sort(key=lambda r: r["sym"])

    ok = [r for r in results if r.get("ok")]
    skipped = [r for r in results if not r.get("ok")]
    by_src = {}
    for r in ok:
        by_src[r["source"]] = by_src.get(r["source"], 0) + 1
    print(f"\nscanned {len(results)}: {len(ok)} with a live bar "
          f"(source {by_src}), {len(skipped)} skipped")
    for r in skipped:
        print(f"  skip {r['sym']}: {r.get('skip')}")

    if a.status:
        print(f"\n{'symbol':<8}{'base':>6}{'live':>6}  change")
        for r in ok:
            ch = "" if r["base"] == r["live"] else \
                 f"<- {DIR_WORD[r['base']]} -> {DIR_WORD[r['live']]}"
            print(f"{r['sym']:<8}{r['base']:>+6d}{r['live']:>+6d}  {ch}")
        return 0

    alerts = []
    for r in ok:
        for e in r.get("events", []):
            key = f"{r['sym']}|{session_date}|{e['kind']}|{e['direction']}"
            if st["asserted"].get(key):
                print(f"  already alerted this session: {key}")
                continue
            alerts.append((r, e, key))

    print(f"\n{len(alerts)} new intraday alert(s)")
    posted, failed = 0, 0
    for r, e, key in alerts:
        msg = render(r["sym"], e, r["spec"], sample_at, r.get("flip"),
                     r.get("prev_close"), close_at)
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

    if len(st["asserted"]) > 4000:
        st["asserted"] = {}
    st["last_sample"] = sample_at
    if not a.dry_run:
        save_state(st)
        print(f"\nposted {posted} DM(s), {failed} failed; state updated")
    return 0 if failed == 0 else 1



if __name__ == "__main__":
    sys.exit(main())
