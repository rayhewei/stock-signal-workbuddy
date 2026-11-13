"""
Trend monitor for the ONE-MONTH book (11 US symbols).

WHAT THIS BOOK IS
-----------------
The 11 symbols whose frozen config passed the pre-registered OOS test under the
**one-month horizon**: a 15% move only counts as a trend if it is reachable
within 21 trading bars of the leg's start. It is a SEPARATE book from the
34-symbol anytime-15% monitor (monitor.py):

    monitor.py            strategy.py            state/state.json
    us_month_monitor.py   us_month_strategy.py   state/us_month_state.json

Why separate: different selection criterion (different ground truth), different
freeze records (reports/batchmy_freeze.json, batchmz_freeze.json), and therefore
a different watermark. Sharing either file would let a one-month symbol inherit
an anytime label and vice versa. Every Slack message carries the criterion so a
reader can never confuse the two.

WHAT IT DOES
------------
Once per trading day after the US close:
  1. downloads 5 years of daily bars per symbol,
  2. recomputes the frozen state path from scratch,
  3. finds state transitions on bars newer than the last processed bar,
  4. posts one Slack DM per transition — labelled against the ONE-MONTH rule —
  5. advances the per-symbol watermark.

LABELLING (the only real difference from monitor.py)
----------------------------------------------------
A leg is judged by its best close inside the first 21 bars, not by where the
position happened to exit:

    SUCCESS   a ±15% move happened within 21 bars, in the trade's direction
    FAILURE   a ±15% move happened within 21 bars, against the trade
    PARTIAL   no ±15% move inside 21 bars (the model held, the move did not come)

A leg that eventually moved 30% over 60 bars is PARTIAL here, because it did not
qualify as a one-month trend — which is exactly the point of this book.

DELIVERY
--------
Slack DM via bot token (webhooks cannot open a DM):
    users.lookupByEmail -> conversations.open -> chat.postMessage
Secrets: SLACK_BOT_TOKEN, SLACK_USER.

USAGE
  python us_month_monitor.py                # normal run
  python us_month_monitor.py --dry-run      # print the DMs, post nothing
  python us_month_monitor.py --backfill 60  # report transitions in the last 60 bars
  python us_month_monitor.py --status       # show the current state of every symbol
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
import us_month_strategy as strategy  # noqa: E402
import earnings                      # noqa: E402

_REL: dict = {}


def state_of(df, sym):
    """Frozen state path with the earnings blackout applied (see earnings.py)."""
    path = strategy.build_state(df, sym)
    if not _REL:
        return path
    return earnings.apply_blackout(path, df["date"].tolist(), _REL.get(sym, []))

STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "state", "us_month_state.json")
TOKEN_ENV = "SLACK_BOT_TOKEN"
USER_ENV = "SLACK_USER"
DEFAULT_SLACK_USER = "rayhewei@gmail.com"
MOVE_THRESHOLD = strategy.MOVE_THRESHOLD   # 0.15, unchanged
HORIZON = strategy.HORIZON                 # 21 trading bars = one month
MIN_BARS = int(os.environ.get("MONITOR_MIN_BARS", "250"))
SLACK_API = "https://slack.com/api/"
BOOK = "ONE-MONTH BOOK"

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
# one-month labelling
# ---------------------------------------------------------------------------
def leg_stats(close: np.ndarray, s: int, t: int, sign: int) -> dict:
    """Best/worst signed close move inside the first HORIZON bars of the leg."""
    end = min(t, s + HORIZON)
    seg = close[s:end + 1]
    entry = float(close[s])
    signed = (seg / entry - 1.0) * sign
    best = float(np.nanmax(signed))
    worst = float(np.nanmin(signed))
    if best >= MOVE_THRESHOLD:
        label = "SUCCESS"
    elif -worst >= MOVE_THRESHOLD:
        label = "FAILURE"
    else:
        label = "PARTIAL"
    return {"mfe": best, "mae": worst, "label": label,
            "bars_to_15": int(next((i for i, v in enumerate(signed)
                                    if v >= MOVE_THRESHOLD), -1)),
            "window_bars": int(end - s)}


def find_events(df: pd.DataFrame, state: np.ndarray, after_date: str | None,
                backfill: int | None = None):
    """Transitions on bars strictly after `after_date` (or the last N bars)."""
    dates = df["date"].tolist()
    close = df["close"].to_numpy(float)
    n = len(df)

    if backfill is not None:
        lo = max(1, n - backfill)
    elif after_date:
        lo = next((i for i, d in enumerate(dates) if d > after_date), n)
        lo = max(1, lo)
    else:
        lo = n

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
                      **{k: v for k, v in leg_stats(close, s, t, sign).items()})
            ev["mfe_pct"] = ev.pop("mfe") * 100.0
            ev["mae_pct"] = ev.pop("mae") * 100.0
            (opens if started else closes).append(ev)
        events.extend(closes + opens)
    return events


# ---------------------------------------------------------------------------
# Slack
# ---------------------------------------------------------------------------
def render(sym: str, e: dict) -> dict:
    cfg = strategy.FROZEN[sym]
    arrow = "🔺" if e["sign"] == 1 else "🔻"
    head = (f"{arrow} *{sym} — {e['direction']} trend "
            f"{'STARTED' if e['kind'] == 'START' else 'ENDED'}*  "
            f"_{BOOK} · one-month 15%_")

    if e["kind"] == "START":
        body = (f"• Symbol: *{sym}*\n"
                f"• Direction: *{e['direction']}*\n"
                f"• Start date: *{e['start_date']}*\n"
                f"• Entry price (close): {e['entry_px']:.2f}\n"
                f"• Watch: ±15% within *{HORIZON} trading bars* "
                f"of the start bar")
    else:
        if e["label"] == "SUCCESS":
            verdict = (f"peak {e['mfe_pct']:+.1f}% on bar {e['bars_to_15']} of the "
                       f"window (≤{HORIZON}) → one-month 15% YES")
        elif e["label"] == "FAILURE":
            verdict = (f"moved {e['mae_pct']:+.1f}% against inside the window → "
                       f"one-month 15% AGAINST")
        else:
            verdict = (f"no ±15% inside {HORIZON} bars (best {e['mfe_pct']:+.1f}%) → "
                       f"did NOT qualify as a monthly trend")
        body = (f"• Symbol: *{sym}*\n"
                f"• Direction: *{e['direction']}*\n"
                f"• Start date: {e['start_date']}  →  End date: *{e['date']}*\n"
                f"• Trade at exit: {e['entry_px']:.2f} → {e['exit_px']:.2f} "
                f"({e['move_pct']:+.2f}% over {e['bars']} bars)\n"
                f"• One-month test: {verdict}")

    note = (f"• Criterion: *15% price change within one month* "
            f"({HORIZON} trading bars) — NOT the anytime-15% book")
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
                          backfill=a.backfill)
        print(f"{sym:5s} bars={len(df):5d} last={df['date'].iloc[-1]} "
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
                all_ok = False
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
        if (advanced or
                json.dumps(st.get("slack", {}), sort_keys=True) != before_slack):
            save_state(st)
            print(f"watermarks now: {json.dumps(wm, sort_keys=True)}")
        else:
            print("nothing to commit — watermark and slack cache unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
