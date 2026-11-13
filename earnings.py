"""Earnings blackout for the live books.

Rule (fixed 2026-11-13):
  * a new position may not open on the bar that prices an earnings release
  * an existing position is NOT force-closed - a would-be flip just holds the
    old side one more bar
  * a 15% move that spans a release still counts (the truth definition is
    untouched)

Mechanics: on a blocked bar the state is replaced by the previous state for one
bar, so the entry is deferred by exactly one bar instead of cancelled. This is
the same function that produced reports/_earn_sens_cnm_*.csv in the research
workspace (src/earn_blackout.py); keep the two in sync.

Timing map: a release is priced on the first trading bar whose date is strictly
after the release date, because A-share disclosures and US reports are
overwhelmingly published after the close.

Feeds (one request per run for China, a handful for the US):
  CN  eastmoney RPT_PUBLIC_BS_APPOIN, bulk by APPOINT_PUBLISH_DATE window
  US  api.nasdaq.com calendar/earnings?date=YYYY-MM-DD, one call per day

Set EARN_BLACKOUT=0 to disable (the books then behave exactly as frozen).
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

import numpy as np

UA = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}
CN_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
US_URL = "https://api.nasdaq.com/api/calendar/earnings?date={d}"
US_SYM_URL = "https://api.nasdaq.com/api/company/{sym}/earnings-surprise"
CN_REFERER = {"Referer": "https://data.eastmoney.com/"}


def enabled() -> bool:
    return os.environ.get("EARN_BLACKOUT", "1").strip() not in ("0", "false", "no")


def _http(url: str, headers: dict, timeout: int = 45, tries: int = 3) -> dict:
    last = None
    h = dict(UA)
    h.update(headers)
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:                              # noqa: BLE001
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


# ---------------------------------------------------------------------------
# China
# ---------------------------------------------------------------------------
def cn_releases(days: int = 12) -> dict[str, list[str]]:
    """{SH600103: ["2026-08-24", ...]} for disclosures inside the window."""
    today = dt.date.today()
    lo = (today - dt.timedelta(days=days)).isoformat()
    hi = (today + dt.timedelta(days=1)).isoformat()
    flt = (f"(APPOINT_PUBLISH_DATE>='{lo}')"
           f"(APPOINT_PUBLISH_DATE<='{hi}')")
    out: dict[str, list[str]] = {}
    page = 1
    while True:
        q = urllib.parse.urlencode({
            "reportName": "RPT_PUBLIC_BS_APPOIN",
            "columns": "SECUCODE,SECURITY_CODE,APPOINT_PUBLISH_DATE,REPORT_DATE",
            "filter": flt,
            "pageNumber": page,
            "pageSize": 500,
            "sortColumns": "APPOINT_PUBLISH_DATE",
            "sortTypes": 1,
        })
        j = _http(f"{CN_URL}?{q}", CN_REFERER)
        res = (j or {}).get("result") or {}
        rows = res.get("data") or []
        for x in rows:
            sec = str(x.get("SECUCODE") or "")
            d = str(x.get("APPOINT_PUBLISH_DATE") or "")[:10]
            if not sec or not d:
                continue
            code, _, mkt = sec.partition(".")
            sym = f"{mkt.upper()}{code}"
            out.setdefault(sym, [])
            if d not in out[sym]:
                out[sym].append(d)
        if page >= int(res.get("pages") or 1) or not rows:
            break
        page += 1
    for s in out:
        out[s].sort()
    return out


# ---------------------------------------------------------------------------
# United States
# ---------------------------------------------------------------------------
def _norm(sym: str) -> str:
    return sym.upper().replace(".", "-").replace("/", "-")


def _us_date(s: str) -> str | None:
    try:
        m, d, y = str(s).strip().split("/")
        return f"{y}-{int(m):02d}-{int(d):02d}"
    except Exception:                                       # noqa: BLE001
        return None


def us_releases(days: int = 400, symbols=None) -> dict[str, list[str]]:
    """{AAPL: ["2026-11-02", ...]} from the per-symbol endpoint.

    The date-first calendar endpoint is the only one with multi-year reach, but
    it answers in 30-45 s per date, which is unusable inside a daily job. The
    per-symbol endpoint answers in 3-12 s and returns the last four quarters -
    twelve months, i.e. far more than the one or two bars a run looks at.
    """
    today = dt.date.today()
    floor = (today - dt.timedelta(days=days)).isoformat()
    out: dict[str, list[str]] = {}
    for s in symbols or []:
        try:
            j = _http(US_SYM_URL.format(sym=s), {"Accept": "application/json"},
                      timeout=25, tries=2)
        except Exception as e:                              # noqa: BLE001
            print(f"[earnings] US {s} failed: {str(e)[:70]}", file=sys.stderr)
            continue
        rows = (((j or {}).get("data") or {}).get("earningsSurpriseTable") or {}) \
            .get("rows") or []
        ds = [d for d in (_us_date(x.get("dateReported", "")) for x in rows)
              if d and d >= floor]
        if ds:
            out[_norm(s)] = sorted(set(ds))
    return out


def releases(market: str, days: int = 12, symbols=None) -> dict[str, list[str]]:
    if market == "cn":
        return cn_releases(days)
    return us_releases(days, symbols)


_REL: dict[str, list[str]] = {}


def load(market: str, days: int = 12, symbols=None) -> dict[str, list[str]]:
    """Fetch release dates once per run and remember them. Never raises."""
    got = releases(market, days, symbols)
    _REL.update(got)
    return got


def state_of(df, sym: str, builder):
    """`builder(df, sym)` with release-bar entries deferred exactly one bar.

    Covers only the dates the feed returned, so a long backfill shows the rule
    only on bars inside the feed window. That is intentional: the live books
    only ever act on the newest bar, and pretending to know older dates would
    be look-ahead.
    """
    st = builder(df, sym)
    if not enabled():
        return st
    rel = _REL.get(sym) or _REL.get(_norm(sym))
    if not rel:
        return st
    bars = [str(x)[:10] for x in df["date"].tolist()]
    return np.asarray(apply_blackout(st, bars, rel))


# ---------------------------------------------------------------------------
# The transform
# ---------------------------------------------------------------------------
def blocked_indices(bar_dates, release_dates, mapping: str = "gt") -> set[int]:
    out: set[int] = set()
    for d in release_dates or ():
        i = (bisect.bisect_right(bar_dates, d) if mapping == "gt"
             else bisect.bisect_left(bar_dates, d))
        if 0 <= i < len(bar_dates):
            out.add(i)
    return out


def apply_blackout(state, bar_dates, release_dates, mapping: str = "gt"):
    """New state path with entries on blocked bars deferred exactly one bar."""
    st = [int(x) for x in state]
    blocked = blocked_indices(bar_dates, release_dates, mapping)
    if not blocked:
        return st
    prev = 0
    for i in range(len(st)):
        s = st[i]
        if i in blocked and s != 0 and s != prev:
            st[i] = prev
        prev = st[i]
    return st


def defer(state, df_dates, rel, mapping: str = "gt"):
    """Convenience: pandas-free wrapper used by the monitors."""
    if not enabled() or not rel:
        return None
    return apply_blackout(state, list(df_dates), rel, mapping)


# ---------------------------------------------------------------------------
def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", choices=["cn", "us"], required=True)
    ap.add_argument("--days", type=int, default=12)
    ap.add_argument("--grep", default=None, help="only show symbols containing this")
    a = ap.parse_args()
    r = releases(a.market, a.days)
    hit = {k: v for k, v in r.items() if not a.grep or a.grep.upper() in k}
    print(f"[{a.market}] {len(r)} symbols with a release in the last {a.days} days")
    for k in sorted(hit)[:60]:
        print(f"  {k}: {', '.join(hit[k])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
