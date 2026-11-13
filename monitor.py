"""
Trend monitor for the QUALIFIED symbols (5 from batch 2, 29 from batch 3).

WHAT IT DOES
------------
Once per trading day (GitHub Actions cron, after the US close) it:
  1. downloads 5 years of daily bars for each symbol,
  2. recomputes the FROZEN strategy's state path from scratch,
  3. finds every state transition that happened on a bar NEWER than the last bar
     already processed,
  4. posts one Slack message per transition, and
  5. advances the watermark.

WHY IT RECOMPUTES FROM SCRATCH RATHER THAN TRACKING A POSITION
--------------------------------------------------------------
The frozen strategy is a pure causal function of the price history, so the whole
state path can be rebuilt deterministically on every run. That means the monitor
never has to trust a stored position: if the runner is replaced, if the repo is
cloned elsewhere, or if a run is missed for a week, the path — and therefore the
start date and entry price of any open trend — is still recovered exactly. The
only thing that must persist is the watermark: the last bar already reported, kept
PER SYMBOL, in state/state.json, committed back by the workflow. Per-symbol
watermarks mean a failed fetch for one symbol can never swallow another symbol's
transition.

TRANSITION SEMANTICS
--------------------
  state[t] in {+1 BULLISH, -1 BEARISH, 0 NEUTRAL}
  prev != +1 and cur == +1   -> BULLISH START  on bar t
  prev == +1 and cur != +1   -> BULLISH END    on bar t
  prev != -1 and cur == -1   -> BEARISH START  on bar t
  prev == -1 and cur != -1   -> BEARISH END    on bar t

Entry price = close of the start bar, exit price = close of the end bar. Both are
known only after that bar's close, which is why the job runs after the close.

DELIVERY — SLACK DIRECT MESSAGE
-------------------------------
Messages go to a user as a DM, not to a channel. An incoming webhook cannot do
this: webhooks are bound to one channel at creation time. So this uses a bot
token and the Web API instead:

    users.lookupByEmail   email -> user id      (or set SLACK_USER to a U... id)
    conversations.open    user id -> DM channel (idempotent, cached)
    chat.postMessage      send

Two secrets are therefore needed instead of one:
    SLACK_BOT_TOKEN   xoxb-...   (bot token)
    SLACK_USER        optional; a U.../W... id. Defaults to rayhewei@gmail.com,
                      which is resolved by email and needs the users:read.email
                      scope. Setting the id directly avoids needing that scope.

USAGE
-----
  python monitor.py                 # normal run
  python monitor.py --dry-run       # print the messages, post nothing
  python monitor.py --backfill 60   # report transitions in the last 60 bars
  python monitor.py --status        # show the current state of every symbol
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
import strategy  # noqa: E402
import earnings    # noqa: E402

STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "state", "state.json")
TOKEN_ENV = "SLACK_BOT_TOKEN"          # xoxb-...
USER_ENV = "SLACK_USER"                # U.../W... id, or an email address
DEFAULT_SLACK_USER = "rayhewei@gmail.com"
MOVE_THRESHOLD = 0.15
# Below this many bars the rolling windows (slow gates are 200-250 bars) cannot
# be trusted, so the run ignores the fetch instead of scoring it. This is a data
# guard, not a strategy change: nothing about the emitted signals differs while
# the history is intact. Added after Yahoo began answering ATYR with 2 bars.
MIN_BARS = int(os.environ.get("MONITOR_MIN_BARS", "250"))
SLACK_API = "https://slack.com/api/"

# errors that will not fix themselves — retrying them just wastes a run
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
    # tolerate the older single-watermark format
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
# transition detection
# ---------------------------------------------------------------------------
def find_events(df: pd.DataFrame, state: np.ndarray, after_date: str | None,
                backfill: int | None = None):
    """
    Return a list of event dicts for transitions on bars strictly after
    `after_date`. If `backfill` is given, look at the last `backfill` bars instead.
    """
    dates = df["date"].tolist()
    close = df["close"].to_numpy(float)
    n = len(df)

    if backfill is not None:
        lo = max(1, n - backfill)
    elif after_date:
        # first bar strictly after the watermark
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
            # walk back to the bar where this leg opened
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


def run_start(sym: str, e: dict) -> int:
    """State sign currently held at the end of the event (for --status)."""
    return e["sign"] if e["kind"] == "START" else 0


# ---------------------------------------------------------------------------
# Slack
# ---------------------------------------------------------------------------
def render(sym: str, e: dict) -> dict:
    cfg = strategy.FROZEN[sym]
    arrow = "🔺" if e["sign"] == 1 else "🔻"
    head = (f"{arrow} *{sym} — {e['direction']} trend "
            f"{'STARTED' if e['kind'] == 'START' else 'ENDED'}*")

    if e["kind"] == "START":
        body = (f"• Symbol: *{sym}*\n"
                f"• Direction: *{e['direction']}*\n"
                f"• Start date: *{e['start_date']}*\n"
                f"• Entry price (close): {e['entry_px']:.2f}")
    else:
        body = (f"• Symbol: *{sym}*\n"
                f"• Direction: *{e['direction']}*\n"
                f"• Start date: {e['start_date']}  →  End date: *{e['date']}*\n"
                f"• Entry {e['entry_px']:.2f} → Exit {e['exit_px']:.2f}\n"
                f"• Move over the trend: {e['move_pct']:+.2f}% ({e['label']})\n"
                f"• Bars held: {e['bars']}")

    model = f"• Model: `{cfg['spec']}`"
    return {"text": f"{head}\n{body}\n{model}"}


class SlackError(Exception):
    """A permanent failure: the run should stop and the watermark stay put."""
    def __init__(self, method: str, err: str):
        super().__init__(f"{method}: {err}")
        self.method, self.err = method, err


def slack_call(method: str, token: str, params: dict | None = None,
               body: dict | None = None, timeout: int = 30):
    """
    One Slack Web API call.

    Returns (ok, payload, error, permanent). Slack answers 200 even on failure and
    puts the reason in {"ok": false, "error": "..."} — so the body, not the HTTP
    status, decides. 429 carries a Retry-After header and is the one case worth
    sleeping for.
    """
    headers = {"Authorization": f"Bearer {token}",
               "User-Agent": "trend-monitor/1.0"}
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
    """User id from a U.../W... id or an email address. Cached in state.json."""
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


def post_dm(token: str, channel: str, text: str, attempts: int = 3) -> tuple[bool, str | None]:
    """Send one message to an already-open DM channel."""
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
    ap.add_argument("--earn-days", type=int, default=400,
                    help="release-date lookback; only bars inside this window can be blocked")
    ap.add_argument("--symbols", nargs="*", default=None)
    a = ap.parse_args()

    syms = a.symbols or strategy.SYMBOLS
    if earnings.enabled():
        try:
            rel = earnings.load("us", a.earn_days, symbols=syms)
            print(f"[earnings] {len(rel)} of {len(syms)} tickers reported in "
                  f"the last {a.earn_days} days")
        except Exception as e:                            # noqa: BLE001
            print(f"[earnings] release feed failed ({str(e)[:90]}) - "
                  f"running WITHOUT the blackout", file=sys.stderr)
    st = load_state()
    token = os.environ.get(TOKEN_ENV, "").strip()
    user_ref = (os.environ.get(USER_ENV, "").strip() or DEFAULT_SLACK_USER)

    if a.status:
        for sym in syms:
            df = fetch(sym)
            s = earnings.state_of(df, sym, strategy.build_state)
            cur, d = int(s[-1]), df["date"].iloc[-1]
            word = {1: "BULLISH", -1: "BEARISH", 0: "NEUTRAL"}[cur]
            # walk back to the bar where the current regime opened — this works
            # for NEUTRAL too, so "NEUTRAL since" means "flat since", not "today"
            j = len(s) - 1
            while j > 0 and int(s[j - 1]) == cur:
                j -= 1
            since = df['date'].iloc[j]
            held = len(s) - 1 - j
            if cur == 0:
                print(f"{sym:5s} {d}  {word:8s}  flat since {since} "
                      f"({held} bars)  model={strategy.FROZEN[sym]['spec']}")
            else:
                print(f"{sym:5s} {d}  {word:8s}  since {since} "
                      f"({held} bars)  model={strategy.FROZEN[sym]['spec']}")
        return

    if not token and not a.dry_run:
        print(f"!! {TOKEN_ENV} is not set — nothing will be posted. "
              f"Use --dry-run to preview.", file=sys.stderr)
        return 2

    wm = st.get("last_date", {})
    before_slack = json.dumps(st.get("slack", {}), sort_keys=True)
    slack_cache = st.setdefault("slack", {})
    print("watermarks: " + (", ".join(f"{k}={wm.get(k)}" for k in syms) or "none"))

    channel = None
    if not a.dry_run:
        try:
            uid = resolve_user(token, user_ref, slack_cache)
            channel = open_dm(token, uid, slack_cache)
            print(f"slack: DM to {user_ref} -> user {uid}, channel {channel}")
        except SlackError as e:
            # permanent (bad token, missing scope) — fail the run loudly rather
            # than silently dropping messages and advancing the watermark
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
            # do NOT advance this symbol's watermark: its events must not be lost
            print(f"{sym}: FETCH FAILED {e} (watermark left at {wm.get(sym)})")
            continue
        if len(df) < MIN_BARS:
            # e.g. ATYR, whose feed collapsed to two bars: scoring that would
            # emit noise and burn the watermark, losing whatever printed later
            print(f"{sym}: only {len(df)} bars returned (need {MIN_BARS}) — "
                  f"ignoring this fetch, watermark left at {wm.get(sym)}")
            continue
        s = earnings.state_of(df, sym, strategy.build_state)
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
