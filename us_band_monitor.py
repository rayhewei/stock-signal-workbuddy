"""
Trend monitor for the US FOUR-BAND book (196 symbols).

WHAT THIS BOOK IS
-----------------
Every US name in the 526-name nge pool that passes at least one of the four band
gates. A band is a SCORING clock: how much the price has to travel and how many
trading bars it gets to do it. Each symbol keeps the config it was frozen with -
the band only decides how that symbol's legs are judged.

    X   11% first crossed within  1..5  bars   gate >90%
    M   15% first crossed within  1..15 bars   gate >90%
    A   15% first crossed within  1..21 bars   gate >80%
    B   15% first crossed within 22..33 bars   gate >80%

The bands are NOT mutually exclusive (433 of the 947 monitored symbols pass more
than one). Every symbol is watched on the STRONGEST band it passes - X > M > A >
B - which is what band_profile.py records for it. A fast name is therefore never
judged on a slow clock, and a slow name is never failed for not being fast.

This file replaces the two US single-criterion books that ran before 2026-11-17
(the 34-name anywhere-15% book and the 11-name one-month book). File map:

    ashare_band_monitor.py   ashare_band_strategy.py   state/ashare_band_state.json
    us_band_monitor.py       us_band_strategy.py       state/us_band_state.json

WHAT IT DOES
------------
Once per trading day after the US close:
  1. downloads 5 years of daily bars per symbol,
  2. recomputes the frozen state path from scratch,
  3. finds state transitions on bars newer than the last processed bar,
  4. posts one Slack DM per transition - labelled on that symbol's band,
  5. advances the per-symbol watermark.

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

DELIVERY
--------
Slack DM via bot token (webhooks cannot open a DM):
    users.lookupByEmail -> conversations.open -> chat.postMessage
Secrets: SLACK_BOT_TOKEN, SLACK_USER.

USAGE
  python us_band_monitor.py                # normal run
  python us_band_monitor.py --dry-run      # print the DMs, post nothing
  python us_band_monitor.py --backfill 60  # report transitions in the last 60 bars
  python us_band_monitor.py --status       # show the current state of every symbol
  python us_band_monitor.py --symbols AAPL MSFT   # subset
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
from datetime import datetime, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import us_band_strategy as strategy  # noqa: E402
import earnings                      # noqa: E402
import band_profile                  # noqa: E402
from band_lines import expected_end_text, target_price_line  # noqa: E402
import ctx                           # noqa: E402

_REL: dict = {}
_MKT = None


def needs_ctx(sym: str) -> bool:
    """True when the frozen config scores a context term (needs the index frame)."""
    return (strategy.FROZEN.get(sym) or {}).get("family") == "context"


def market_frame():
    """SPY/QQQ/IWM/^VIX frame, fetched once per run and only if needed."""
    global _MKT
    if _MKT is None:
        print("[ctx] loading SPY, QQQ, IWM, ^VIX for the context symbols",
              file=sys.stderr)
        _MKT = ctx.us_frame(fetch)
        print(f"[ctx] {len(_MKT)} index dates, "
              f"{_MKT['date'].iloc[0]} -> {_MKT['date'].iloc[-1]}",
              file=sys.stderr)
    return _MKT


def state_of(df, sym):
    """Frozen state path with the earnings blackout applied (see earnings.py)."""
    mkt = market_frame() if needs_ctx(sym) else None
    path = strategy.build_state(df, sym, mkt)
    if not _REL:
        return path
    return earnings.apply_blackout(path, df["date"].tolist(), _REL.get(sym, []))

STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "state", "us_band_state.json")
TOKEN_ENV = "SLACK_BOT_TOKEN"
USER_ENV = "SLACK_USER"
DEFAULT_SLACK_USER = "rayhewei@gmail.com"
MIN_BARS = int(os.environ.get("MONITOR_MIN_BARS", "250"))
SLACK_API = "https://slack.com/api/"
BOOK = "US FOUR-BAND"

# Fallback clock when a symbol is missing from band_profile (should not happen:
# the roster and the profile are generated from the same CSV).
DEFAULT_BAND = ("A", 0.15, 21)


def band_of(sym: str):
    """(band, threshold, window) - the clock this symbol's legs are judged on."""
    p = band_profile.get(sym)
    if not p or "band" not in p:
        return DEFAULT_BAND
    return (p["band"], float(p["thr"]), int(p["win"]))

PERMANENT_ERRORS = {
    "invalid_auth", "not_authed", "account_inactive", "token_revoked",
    "no_permission", "missing_scope", "user_not_found", "channel_not_found",
    "is_archived", "cannot_dm_bot", "cannot_dm_self", "user_disabled",
    "invalid_email", "not_in_channel", "ekm_access_denied",
}

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"),
    "Accept": "application/json",
}


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------
def fetch(symbol: str, rng: str = "5y", interval: str = "1d", tries: int = 4) -> pd.DataFrame:
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?range={rng}&interval={interval}&includeAdjustedClose=true"
           f"&events=div%2Csplit")
    last = None
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=45) as r:
                payload = json.loads(r.read().decode("utf-8"))
            res = payload["chart"]["result"][0]
            ts = res["timestamp"]
            q = res["indicators"]["quote"][0]
            rows = []
            for i, t in enumerate(ts):
                rows.append({
                    "date": datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d"),
                    "open": q["open"][i], "high": q["high"][i],
                    "low": q["low"][i], "close": q["close"][i],
                    "volume": q["volume"][i],
                })
            df = pd.DataFrame(rows)
            df = df[df["close"].notna()].reset_index(drop=True)
            for c in ("open", "high", "low", "close", "volume"):
                df[c] = pd.to_numeric(df[c], errors="coerce")
            return df
        except Exception as e:                       # noqa: BLE001
            last = e
            time.sleep(1.5 * (a + 1))
    raise RuntimeError(f"fetch failed for {symbol}: {last}")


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
    st["updated_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2, sort_keys=True)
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
    """Transitions on bars strictly after `after_date` (or the last N bars)."""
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
        # The deployment seeds every symbol's watermark on its first pass, so
        # `lo = n` used to skip the very bar that carries the current trend
        # transition - e.g. TWLO's 2026-11-17 BEARISH START was never alerted:
        # the watermark was already parked on 11-17 by the time the flip was
        # confirmed, and every later run only scanned bars strictly after it.
        # Examining the final bar exactly once is safe: the watermark is still
        # advanced to that same bar, so the next run scans only newer bars and
        # the event cannot be posted twice.
        lo = max(1, n - 1)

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
            ev = dict(kind="START" if started else "END", direction=word, sign=sign,
                      date=dates[t], start_date=dates[s],
                      entry_px=entry_px, exit_px=exit_px,
                      move_pct=signed * 100.0, bars=int(t - s),
                      band=band, thr=thr, win=win,
                      **leg_stats(close, s, t, sign, thr, win))
            ev["mfe_pct"] = ev.pop("mfe") * 100.0
            ev["mae_pct"] = ev.pop("mae") * 100.0
            (opens if started else closes).append(ev)
        events.extend(closes + opens)
    return events


# ---------------------------------------------------------------------------
# Slack
# ---------------------------------------------------------------------------
CATEGORIES = (
    ("X", "11% ≤5d"),
    ("M", "15% ≤15d"),
    ("A", "15% ≤21d"),
    ("B", "15% 22–33d"),
)


def fast_slow_lines(sym: str, e: dict) -> str:
    """The two facts the owner asked every alert to carry: trading days, success rate.

    Trading days is stated twice because they answer different questions:
      * this leg  - how many bars the labelled leg has actually lasted so far
                    (day 1 on a START, the full length on an END);
      * history   - how many bars this stock usually needs to travel 15% / 11%
                    (medians over its whole ground-truth leg history).
    Success rate is category-matched: the stock is scored against the clock of
    each category its moves actually land in (X = 11% within 5 bars,
    M = 15% within 15, A = 15% within 21, B = 15% in 22-33), so a slow stock is
    never held to a fast clock. A dash means the category has no OOS sample yet.
    """
    p = band_profile.get(sym)
    if not p:
        return ""
    days = f"day {int(e['bars']) + 1} of this leg"
    if p.get("med15"):
        days += (f" · history median *{p['med15']} bars* to 15% "
                 f"(*{p['med11']}* to 11%)")
    else:
        days += " · no history median"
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
    etd = expected_end_text(e["start_date"], e["win"], p.get("med15"),
                            e["kind"], e.get("date"), int(e.get("bars") or 0), watch)
    return (f"\n• Category: *{watch}* "
            f"({e['thr'] * 100:.0f}% within {e['win']} bars)\n"
            f"• Expected trend end date: {etd}\n"
            f"• Trading days: {days}\n"
            f"• Success rate (by band, OOS): {rate}")


def render(sym: str, e: dict) -> dict:
    cfg = strategy.FROZEN[sym]
    arrow = "🔺" if e["sign"] == 1 else "🔻"
    band, thr_pct, win = e["band"], e["thr"] * 100, e["win"]
    head = (f"{arrow} *{sym} [{band}] — {e['direction']} trend "
            f"{'STARTED' if e['kind'] == 'START' else 'ENDED'}*  "
            f"_{BOOK} · {thr_pct:.0f}% in {win} bars_")

    if e["kind"] == "START":
        body = (f"• Symbol: *{sym}*\n"
                f"• Trend type: *{e['direction']}*\n"
                f"• Start date: *{e['start_date']}*\n"
                f"• Entry price (close): {e['entry_px']:.2f}\n"
                f"{target_price_line(e['entry_px'], e['thr'], e['sign'], band, win)}\n"
                f"• Watch: ±{thr_pct:.0f}% within *{win} trading bars* "
                f"of the start bar (band {band})")
    else:
        if e["label"] == "SUCCESS":
            verdict = (f"peak {e['mfe_pct']:+.1f}% on bar {e['bars_to_move']} of the "
                       f"window (≤{win}) → {thr_pct:.0f}% in {win} bars YES")
        elif e["label"] == "FAILURE":
            verdict = (f"moved {e['mae_pct']:+.1f}% against inside the window → "
                       f"{thr_pct:.0f}% AGAINST")
        else:
            verdict = (f"no ±{thr_pct:.0f}% inside {win} bars (best "
                       f"{e['mfe_pct']:+.1f}%) → did NOT reach the {band} gate")
        body = (f"• Symbol: *{sym}*\n"
                f"• Trend type: *{e['direction']}*\n"
                f"• Start date: {e['start_date']}  →  End date: *{e['date']}*\n"
                f"• Trade at exit: {e['entry_px']:.2f} → {e['exit_px']:.2f} "
                f"({e['move_pct']:+.2f}% over {e['bars']} bars)\n"
                f"• Band test ({band}): {verdict}")
    body += fast_slow_lines(sym, e)

    note = (f"• Criterion: *{thr_pct:.0f}% price change in {win} trading bars* "
            f"(band {band} - the strongest gate this symbol passes) - not a "
            f"single fixed window")
    if earnings.enabled():
        note += ("\n• Earnings blackout: no new entry on an earnings-release "
                 "bar; entry resumes the next bar (T+1). Open positions are "
                 "NOT force-closed and a 15% move that spans earnings still "
                 "counts. 财报日不新开仓，次日恢复；老仓不动。")
    model = f"• Model: `{cfg['spec']}` · tier {cfg['tier']} · mx-freeze-v1"
    return {"text": f"{head}\n{body}\n{note}\n{model}"}


class SlackError(Exception):
    def __init__(self, method: str, err: str):
        super().__init__(f"{method}: {err}")
        self.method, self.err = method, err


def slack_call(method: str, token: str, params: dict | None = None,
               body: dict | None = None, timeout: int = 30):
    headers = {"Authorization": f"Bearer {token}",
               "User-Agent": "us-month-monitor/1.0"}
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
            except (TypeError, ValueError):      # noqa: PERF203
                time.sleep(2.0)
            return False, None, "ratelimited", False
        try:
            j = json.loads(raw)
        except json.JSONDecodeError:
            return False, None, f"http{e.code}: {raw[:200]}", True
    except Exception as e:                        # noqa: BLE001
        return False, None, f"network: {e}", False

    if j.get("ok"):
        return True, j, None, True
    err = str(j.get("error", "unknown_error"))
    return False, None, err, err in PERMANENT_ERRORS


def resolve_user(token: str, ref: str, cache: dict) -> str:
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


def post_dm(token: str, channel: str, text: str, attempts: int = 3) -> tuple[bool, str | None]:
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
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="print, do not post")
    ap.add_argument("--backfill", type=int, default=None,
                    help="report transitions inside the last N bars")
    ap.add_argument("--status", action="store_true", help="print current state only")
    ap.add_argument("--symbols", nargs="*", default=None)
    ap.add_argument("--earn-days", type=int, default=400,
                    help="how far back to pull earnings dates; only bars inside "
                         "this window can be blocked")
    a = ap.parse_args()

    syms = a.symbols or strategy.SYMBOLS
    if earnings.enabled():
        try:
            _REL.update(earnings.releases("us", days=a.earn_days,
                                          symbols=syms))
            print(f"[earnings] {len(_REL)} of {len(syms)} tickers have a report "
                  f"date inside the last {a.earn_days} days")
        except Exception as e:                            # noqa: BLE001
            print(f"[earnings] release feed failed ({str(e)[:90]}) - running "
                  f"WITHOUT the blackout", file=sys.stderr)

    st = load_state()
    token = os.environ.get(TOKEN_ENV, "").strip()
    user_ref = (os.environ.get(USER_ENV, "").strip() or DEFAULT_SLACK_USER)

    if a.status:
        for sym in syms:
            df = fetch(sym)
            s = state_of(df, sym)
            cur, d = int(s[-1]), df["date"].iloc[-1]
            word = {1: "BULLISH", -1: "BEARISH", 0: "NEUTRAL"}[cur]
            j = len(s) - 1
            while j > 0 and int(s[j - 1]) == cur:
                j -= 1
            since = df["date"].iloc[j]
            held = len(s) - 1 - j
            print(f"{sym:5s} {d}  {word:8s}  since {since} ({held} bars)  "
                  f"model={strategy.FROZEN[sym]['spec']}")
        return

    if not token and not a.dry_run:
        print(f"!! {TOKEN_ENV} is not set — nothing will be posted. "
              f"Use --dry-run to preview.", file=sys.stderr)
        return 2

    wm = st.get("last_date", {})
    before_slack = json.dumps(st.get("slack", {}), sort_keys=True)
    slack_cache = st.setdefault("slack", {})
    print(f"[{BOOK}] watermarks: " +
          (", ".join(f"{k}={wm.get(k)}" for k in syms) or "none"))

    channel = None
    if not a.dry_run:
        try:
            uid = resolve_user(token, user_ref, slack_cache)
            channel = open_dm(token, uid, slack_cache)
            print(f"slack: DM to {user_ref} -> user {uid}, channel {channel}")
        except SlackError as e:
            print(f"!! slack setup failed permanently: {e}", file=sys.stderr)
            return 1
        except Exception as e:                        # noqa: BLE001
            print(f"!! slack setup failed: {e}", file=sys.stderr)
            return 1

    total = 0
    advanced = False

    for sym in syms:
        try:
            df = fetch(sym)
        except Exception as e:                        # noqa: BLE001
            print(f"{sym}: FETCH FAILED {e} (watermark left at {wm.get(sym)})")
            continue
        if len(df) < MIN_BARS:
            print(f"{sym}: only {len(df)} bars returned (need {MIN_BARS}) — "
                  f"ignoring this fetch, watermark left at {wm.get(sym)}")
            continue
        s = state_of(df, sym)
        evs = find_events(df, s, None if a.backfill else wm.get(sym),
                          backfill=a.backfill, clock=band_of(sym))
        print(f"{sym:5s} bars={len(df):5d} last={df['date'].iloc[-1]} "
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
                all_ok = False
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
                print(f"  !! {sym}: one or more posts failed — watermark held at "
                      f"{wm.get(sym)}, the transition will be retried next run")

    print(f"posted {total} message(s)")
    if not a.dry_run and not a.backfill:
        st["last_date"] = wm
        if (advanced or
                json.dumps(st.get("slack", {}), sort_keys=True) != before_slack):
            save_state(st)
            print(f"watermarks now: {json.dumps(wm, sort_keys=True)}")
        else:
            print("nothing to commit — watermark and slack cache unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
