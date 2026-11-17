"""Market-context series for the symbols whose frozen config scores context terms.

WHY THIS EXISTS
---------------
934 of the 947 monitored symbols can be scored from their own bars alone. The
other 13 sit in the `context` family: their rule reads relative strength against
the broad index (rs_spy20 / rs_spy60 / mkt_bull), broad-market trend
(spy_roc20 / spy_sma50_dist / spy_sma200_dist) or the volatility index
(vix / vix_roc20 / vix_pct). Without those four extra series the strategy module
would either raise KeyError or - worse - silently score against NaN.

WHY THE NAMES ARE SPY/QQQ/IWM/VIX EVEN IN THE A-SHARE BOOK
----------------------------------------------------------
The column names are the research ones, frozen. What they HOLD is per market:

    US   SPY           QQQ           IWM           ^VIX
    CN   SH000300      SZ399006      SH000852      CNVIX (derived)

The A-share book must not use the US set: the US close on date D lands hours
after the Shanghai/Shenzhen close on date D, which would be future information
inside every A-share feature. CNVIX is the research proxy for a China VIX - the
20-day realised volatility of the CSI 300, annualised, computed here with the
same formula as src/_cn_ctx.py (sample variance over 20 log returns, x sqrt(252),
x 100).

ALIGNMENT
---------
Left merge onto the broad index's own dates, then ffill - the same rule
features.build_context applies, so a bar where an index did not trade carries
the last known value instead of dropping the row.
"""
from __future__ import annotations

import math

import pandas as pd

# (broad, growth, small) - the volatility series is derived for CN, fetched for US
US_SYMBOLS = ("SPY", "QQQ", "IWM")
CN_SYMBOLS = ("SH000300", "SZ399006", "SH000852")
US_VOL = "^VIX"

# Which symbols need this frame is NOT listed here: the monitors ask the frozen
# record (`strategy.FROZEN[sym]["family"] == "context"`), so the set can never
# drift away from the books. Today that is 3 US (ABT, TMO, VOD) and 10 A-share
# (SH600938, SZ002859, SH601288, SH600228, SZ000905, SH600059, SH601601,
# SZ002969, SH601998, SZ300313).


def realised_vol(closes: list[float], window: int = 20) -> list[float | None]:
    """Annualised realised vol in percent, from the same formula as _cn_ctx.py.

    The first `window + 1` bars are None because there is no full window yet -
    the research file has exactly the same leading gap, and vix_pct is a
    percentile rank that only starts at 120 observations.
    """
    out: list[float | None] = []
    for i in range(len(closes)):
        if i < window + 1:
            out.append(None)
            continue
        w = closes[i - window:i + 1]
        if any(v is None or v <= 0 for v in w):
            out.append(None)
            continue
        lr = [math.log(w[k] / w[k - 1]) for k in range(1, len(w))]
        mu = sum(lr) / len(lr)
        var = sum((x - mu) ** 2 for x in lr) / (len(lr) - 1)
        out.append(math.sqrt(var * 252) * 100.0)
    return out


def _as_series(df: pd.DataFrame, name: str) -> pd.DataFrame:
    return df[["date", "close"]].rename(columns={"close": name}).dropna()


def frame(broad: pd.DataFrame, growth: pd.DataFrame, small: pd.DataFrame,
          vol: pd.DataFrame) -> pd.DataFrame:
    """Merge the four context series onto the broad index's calendar."""
    m = (_as_series(broad, "spy")
         .merge(_as_series(growth, "qqq"), on="date", how="left")
         .merge(_as_series(small, "iwm"), on="date", how="left")
         .merge(_as_series(vol, "vix"), on="date", how="left")
         .ffill())
    return m.reset_index(drop=True)


def us_frame(fetch) -> pd.DataFrame:
    """fetch(symbol) -> DataFrame[date, close]; SPY calendar."""
    broad, growth, small = (fetch(s, "5y") for s in US_SYMBOLS)
    vix = fetch(US_VOL, "5y")
    return frame(broad, growth, small, vix)


def cn_frame(fetch) -> pd.DataFrame:
    """fetch(symbol) -> DataFrame[date, close]; CSI 300 calendar."""
    broad, growth, small = (fetch(s) for s in CN_SYMBOLS)
    vols = realised_vol(broad["close"].astype(float).tolist())
    vix = pd.DataFrame({"date": broad["date"].tolist(), "close": vols}).dropna()
    return frame(broad, growth, small, vix)
