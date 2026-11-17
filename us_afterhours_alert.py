"""
US AFTER-HOURS trend alert — all 196 symbols of the four-band book.

WHAT THIS IS
------------
The owner asked for two Slack direct messages around a new trend:
  1. one hour BEFORE the close  -> us_intraday_alert.py (unconfirmed heads-up)
  2. one hour AFTER the close    -> THIS JOB, re-sent with the confirmed close
     and the live after-hours price, for after-hours trading (16:00-20:00 ET).

By the time this job samples, the regular session has printed. Today's bar is
FINAL (the daily series row for today, or the session's 5-minute prints
aggregated), so the state machine answers with confirmed data:

    base = build_state(history WITHOUT today's final bar)[-1]
    live = build_state(history WITH    today's final bar)[-1]
    alert iff base != live                              <- same predicate

The after-hours price itself NEVER enters the state machine: every frozen
strategy was validated on regular-session daily bars, and thin after-hours
prints would be out-of-distribution. It is reported next to the invalidation
level instead — "if tomorrow's bar sat flat at the after-hours price, would
the trend already flip back?" — which is what an after-hours trader needs and
nothing the frozen definitions are asked to own.

The authoritative daily record remains the late-night band monitor, which
advances the watermark. This job has its own state file and never touches
another job's state.

TIMING (measured, not assumed)
------------------------------
Scheduled workflows here run 30-300 minutes late (src/_gap_crondelay.py).
Target: close + 60 min = 17:00 ET (22:00 UTC in EST, 21:00 UTC in EDT).
Usable window: close .. close+4h (the after-hours session itself). A run that
lands early sleeps towards the target capped by US_AFTERHOURS_MAX_SLEEP_MIN
(45); a run after close+4h exits — after-hours is over and the band monitor
owns the print. Three cron slots (see us-afterhours-alert.yml) place coverage
across both regimes, like the intraday job. Degraded, never wrong.

USAGE
-----
  python us_afterhours_alert.py                  # normal run, posts to Slack
  python us_afterhours_alert.py --dry-run        # print the DMs, post nothing
  python us_afterhours_alert.py --status         # per-symbol base vs live
  python us_afterhours_alert.py --any-time       # ignore the window (testing)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import us_intraday_alert as base   # validated machinery, imported read-only
import us_band_strategy as strategy  # noqa: F401  (SYMBOLS / FROZEN / build_state)
import band_lines                   # noqa: F401  (trend context block)

STATE_PATH = os.path.join(HERE, "state", "us_afterhours_state.json")
# sample one hour after the close, per the owner's spec
LAG_MIN = float(os.environ.get("US_AFTERHOURS_LAG_MIN", "60"))
MAX_SLEEP_MIN = float(os.environ.get("US_AFTERHOURS_MAX_SLEEP_MIN", "45"))
# after-hours ends at close+4h; beyond that the band monitor owns the print
HARD_STOP_HOURS = 4.0
# a later slot rescanning the same session must wait this long (the asserted
# keys already prevent duplicate DMs; this only saves runner time)
RESCAN_GAP_MIN = 90


# ---------------------------------------------------------------------------
# after-hours quote
# ---------------------------------------------------------------------------
def yahoo_post(sym: str, tries: int = 3) -> dict:
    """Today's 5-minute prints INCLUDING pre/post market (own fetch because the
    intraday module deliberately excludes them)."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?range=1d&interval=5m&includePrePost=true")
    last = None
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers=base.HTTP_HEADERS)
            with urllib.request.urlopen(req, timeout=45) as r:
                payload = json.loads(r.read().decode("utf-8"))
            return payload["chart"]["result"][0]
        except Exception as e:                              # noqa: BLE001
            last = e
            time.sleep(1.5 * (a + 1))
    raise RuntimeError(f"yahoo-post {sym}: {last}")


def afterhours_quote(sym: str, close_utc: datetime) -> dict | None:
    """The latest print strictly after the regular close, or None."""
    try:
        res = yahoo_post(sym)
    except Exception:                                       # noqa: BLE001
        return None
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    best = None
    for i, t in enumerate(ts):
        if t <= 0:
            continue
        at = datetime.fromtimestamp(t, tz=timezone.utc)
        if at <= close_utc:
            continue                      # regular session (or earlier) print
        c = q["close"][i]
        if c is None:
            continue
        if best is None or t >= best[0]:
            best = (t, float(c), float(q["volume"][i] or 0.0))
    if best is None:
        return None
    at = datetime.fromtimestamp(best[0], tz=timezone.utc).astimezone(base.NY)
    return {"px": best[1], "volume": best[2], "at": f"{at:%H:%M} ET"}


# ---------------------------------------------------------------------------
# invalidation for the AFTER-hours trader: a flat TOMORROW at price P
# ---------------------------------------------------------------------------
def flip_next_day(df, sym: str, want: int) -> tuple | None:
    """
    Nearest flat-bar price for TOMORROW that would flip the state back to
    `want`. Counterfactual, like the intraday job's flip_level: it asks "had
    the whole next session sat at P, would the trend already be gone?".
    """
    last = str(df["date"].iloc[-1])
    try:
        nd = (datetime.strptime(last, "%Y-%m-%d")
              + timedelta(days=1)).strftime("%Y-%m-%d")
    except ValueError:
        return None
    px = float(df["close"].iloc[-1])
    if px <= 0:
        return None
    found = []

    def state_at(p: float) -> int:
        probe = df.copy()
        probe.loc[len(probe)] = {"date": nd, "open": p, "high": p,
                                 "low": p, "close": p, "volume": 0.0}
        return int(base.build_path(probe, sym)[-1])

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
# state file (own; the intraday state file is never touched)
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
def inspect(sym: str, session_date: str, close_utc: datetime) -> dict:
    out = dict(sym=sym, ok=False, skip=None)
    try:
        df, source, diag = base.fetch_snapshot(sym, session_date)
        out["diag"] = diag
    except Exception as e:                                  # noqa: BLE001
        out["skip"] = f"fetch failed: {str(e)[:70]}"
        return out
    if str(df["date"].iloc[-1]) != session_date:
        # after the close this means the bar is not final yet — scoring a
        # still-building bar is the intraday job's business, not ours
        out["skip"] = "today's final bar is not available yet"
        return out
    if len(df) < base.MIN_BARS:
        out["skip"] = f"too few bars to score: {len(df)} of {base.MIN_BARS}"
        return out
    try:
        path = base.build_path(df, sym)
    except Exception as e:                                  # noqa: BLE001
        out["skip"] = f"build_state failed: {str(e)[:60]}"
        return out
    b_state, l_state = int(path[-2]), int(path[-1])
    close = float(df["close"].iloc[-1])
    out.update(ok=True, source=source, spec=strategy.FROZEN[sym]["spec"],
               bars=len(df), base=b_state, live=l_state,
               close=close,
               prev_close=float(df["close"].iloc[-2]) if len(df) >= 2 else None,
               events=base.make_events(df, path, b_state, l_state, sym),
               ah=afterhours_quote(sym, close_utc))
    for e in out["events"]:
        if e["kind"] == "START":
            try:
                e["flip_next"] = flip_next_day(df, sym, b_state)
            except Exception:                               # noqa: BLE001
                e["flip_next"] = None
    return out


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------
def render(sym: str, e: dict, spec: str, sample_at: str, ah: dict | None,
           close: float, prev_close: float | None, ah_close_at: str) -> dict:
    arrow = "🔺" if e["sign"] == 1 else "🔻"
    head = (f"{arrow} *[US after-hours alert · close confirmed] {sym} — "
            f"{e['direction']} trend "
            f"{'STARTED' if e['kind'] == 'START' else 'ENDED'}*")

    lines = [
        head,
        f"• Symbol: *{sym}*",
        f"• Trend type: *{e['direction']}* "
        f"({'多头' if e['sign'] == 1 else '空头'})",
        band_lines.trend_context(sym, e),
    ]

    if prev_close:
        lines.append(f"• Official close: *{close:.2f}* "
                     f"({(close / prev_close - 1) * 100:+.2f}% vs yesterday)")
    if ah:
        lines.append(f"• After-hours now: *{ah['px']:.2f}* "
                     f"({(ah['px'] / close - 1) * 100:+.2f}% vs close) · "
                     f"last print {ah['at']}")
    else:
        lines.append("• After-hours: no post-close prints yet")

    if e["kind"] == "END":
        lines.append(f"• Ended leg: {e['entry_px']:.2f} → {e['exit_px']:.2f} "
                     f"({e['move_pct']:+.2f}% over {e['bars']} bars, {e['label']})")
    elif e.get("flip_next"):
        px, direction = e["flip_next"]
        relation = "or above" if direction > 0 else "or below"
        lines.append(f"• Invalidation: a flat bar TOMORROW at *{px:.2f}* "
                     f"{relation} flips this trend back "
                     f"(close was {close:.2f})")

    lines.append(f"• Model: `{spec}`")
    lines.append(f"• Sampled: *{sample_at} ET* · regular close {ah_close_at} ET "
                 f"· after-hours session runs to 20:00 ET")
    lines.append("_The late-night band monitor remains the authoritative "
                 "daily record; this DM exists for after-hours trading._")
    return {"text": "\n".join(lines)}


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="print, do not post")
    ap.add_argument("--status", action="store_true",
                    help="print base vs live state for every symbol")
    ap.add_argument("--any-time", action="store_true",
                    help="ignore the sampling window (testing only)")
    ap.add_argument("--symbols", nargs="*", default=None)
    a = ap.parse_args()

    syms = a.symbols or list(strategy.SYMBOLS)
    now = base.now_ny()
    print(f"now {now:%Y-%m-%d %H:%M:%S} %Z   symbols={len(syms)}")

    session_date, _open_utc, close_utc, note = base.resolve_session(syms)
    target = close_utc + timedelta(minutes=LAG_MIN)
    close_ny = close_utc.astimezone(base.NY)
    target_ny = target.astimezone(base.NY)
    print(f"session {session_date}: closed {close_ny:%H:%M} ET, "
          f"target sample {target_ny:%H:%M} ET   [{note}]")

    if not a.any_time:
        nowu = datetime.now(timezone.utc)
        if nowu < close_utc:
            print(f"the {session_date} session is still trading — the "
                  f"intraday job owns this window")
            return 0
        stop = close_utc + timedelta(hours=HARD_STOP_HOURS)
        if nowu >= stop:
            print(f"past {stop.astimezone(base.NY):%H:%M} ET (close + "
                  f"{HARD_STOP_HOURS:.0f}h) — after-hours is over, the band "
                  f"monitor owns this print")
            return 0
        wait = (target - nowu).total_seconds()
        if wait > 5:
            if wait > MAX_SLEEP_MIN * 60:
                print(f"sampling now — target {target_ny:%H:%M} ET is "
                      f"{wait / 60:.0f} min away, cap is {MAX_SLEEP_MIN:.0f}")
            else:
                print(f"waiting {wait / 60:.0f} min until {target_ny:%H:%M} ET")
                if not a.dry_run:
                    time.sleep(wait)
        now = base.now_ny()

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
        if gap < RESCAN_GAP_MIN * 60:
            print(f"already sampled at {prev} ET ({gap / 60:.0f} min ago, "
                  f"gap {RESCAN_GAP_MIN} min) — nothing to do")
            return 0

    token = os.environ.get(base.TOKEN_ENV, "").strip()
    channel = None
    if not a.dry_run:
        if not token:
            print(f"!! {base.TOKEN_ENV} is not set", file=sys.stderr)
            return 2
        channel = base.open_slack_channel(token, os.environ.get(base.USER_ENV, ""),
                                          st["slack"])

    print(f"sampling at {sample_at} ET")
    results = []
    with ThreadPoolExecutor(max_workers=base.WORKERS) as ex:
        futs = {ex.submit(inspect, s, session_date, close_utc): s for s in syms}
        for k, fu in enumerate(as_completed(futs), 1):
            try:
                results.append(fu.result())
            except Exception as e:                          # noqa: BLE001
                results.append(dict(sym=futs[fu], ok=False,
                                    skip=f"crashed: {str(e)[:60]}"))
            if k % 10 == 0:
                print(f"  {k}/{len(futs)}", flush=True)
    results.sort(key=lambda r: r["sym"])

    ok = [r for r in results if r.get("ok")]
    skipped = [r for r in results if not r.get("ok")]
    with_ah = sum(1 for r in ok if r.get("ah"))
    print(f"\nscanned {len(results)}: {len(ok)} with a final bar "
          f"({with_ah} also have an after-hours print), {len(skipped)} skipped")
    for r in skipped[:12]:
        print(f"  skip {r['sym']}: {r.get('skip')}")
    if len(skipped) > 12:
        print(f"  ... and {len(skipped) - 12} more skipped")

    if a.status:
        print(f"\n{'symbol':<8}{'base':>6}{'live':>6}  change")
        for r in ok:
            ch = "" if r["base"] == r["live"] else \
                 f"<- {base.DIR_WORD[r['base']]} -> {base.DIR_WORD[r['live']]}"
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

    print(f"\n{len(alerts)} new after-hours alert(s)")
    posted, failed = 0, 0
    for r, e, key in alerts:
        msg = render(r["sym"], e, r["spec"], sample_at, r.get("ah"),
                     r["close"], r.get("prev_close"), close_at)
        print("-" * 66)
        print(msg["text"])
        if a.dry_run:
            print("(dry-run: not posted)")
            continue
        okp, err = base.post_dm(token, channel, msg["text"])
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
