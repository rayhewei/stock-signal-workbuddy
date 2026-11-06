"""
FROZEN STRATEGIES - ONE-MONTH BOOK (deployment copy).

Scope
-----
The 11 US symbols that passed the pre-registered OOS test under the **one-month
horizon**: a 15% move only counts as a trend if it is reachable within 21 trading
bars of the leg's start pivot. Selection rule `mx-freeze-v1`; the freeze records
live in reports/batchmy_freeze.json and reports/batchmz_freeze.json.

Why a separate file instead of extending strategy.py
----------------------------------------------------
The 34 symbols in strategy.py were selected against the ORIGINAL ground truth
(15% at any time). Mixing both books in one module would let a one-month symbol
silently inherit an anytime label downstream, and the two books would share a
watermark file. They stay separate: this module, us_month_monitor.py,
state/us_month_state.json and its own workflow.

What the horizon does and does not change
-----------------------------------------
It does NOT change the position path. HORIZON is a property of the *scoring*
layer (which ZigZag legs count as ground truth, and the exact null model), not of
the state machine. So build_state() below is bit-identical to the research
harness's state for the same config - verified symbol by symbol against
features.py / models.py / gate.py on the local snapshots (see
src/_usm_emit.py, which refuses to write this file if any bar differs).
What it DOES change is the label attached to a finished leg: a leg that took more
than `horizon` bars to reach 15% is "NO 15% IN 21 BARS", not "SUCCESS".

Semantics
---------
  state[t] in {+1 = BULLISH, -1 = BEARISH, 0 = NEUTRAL}
  state[t] depends only on bars <= t. Pure function of the price history, which
  is why the monitor recomputes the whole path every run.

Strategy kinds present here
---------------------------
  "rule"   weighted sum of causally normalised features -> hysteresis thresholds
  "gate"   sign of a slow regime gate with a minimum dwell (structural)
  "donch"  turtle-style 20-bar breakout with a 5xATR trailing stop (structural)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 1e-12

# The horizon that defines the book. Kept next to the configs so a reader cannot
# mistake this module for the anytime-15% book.
HORIZON = 21          # trading bars, one month
MOVE_THRESHOLD = 0.15

# ---------------------------------------------------------------------------
# Frozen configurations. Rule version: mx-freeze-v1 (horizon 21).
# ---------------------------------------------------------------------------
FROZEN = {
    "ASTS": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.2",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.2,
        "tier": 2,
        "sha256": "c0a170414e555494de34343a1d5222f3052f1ef70834cfc39a5984bb7c2fbf9e",
    },
    "BUD": {
        "kind": "donch",
        "spec": "donch|n20|t5.0",
        "family": "structural",
        "entry_n": 20,
        "exit_atr": 5.0,
        "trail_atr": 5.0,
        "tier": 2,
        "sha256": "e6b83701aff948d8aa832d2332751b05b09dd794b9a910741e7303e90fa992fc",
    },
    "FCX": {
        "kind": "rule",
        "spec": "F1_volstate|u0.35|e0.1",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "4bbf8a1f7468660bf370591e37816ceb262b8c18b5a06df9745d70696ebd18b4",
    },
    "GEO": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.02,
        "tier": 2,
        "sha256": "12aaa85d09eeef8d1c51b890828f62daa9c701450fe30da3c0cad263af3f2fca",
    },
    "GNRC": {
        "kind": "rule",
        "spec": "F3_chop|u0.35|e0.1",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 2,
        "sha256": "f95dff98c645b6c916208f91a63a95e66ca47fa9147192b505b3c63773b9708a",
    },
    "HL": {
        "kind": "rule",
        "spec": "F1_volstate|u0.35|e0.1",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "df4da2ef65e817c705a75c14c1341bf6024c50bf30e82488948f5dcf14a3cd86",
    },
    "LCID": {
        "kind": "gate",
        "spec": "gate_sma|n250|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 10,
        "band": 0.05,
        "tier": 2,
        "sha256": "5d1a3c14753ac2aa1f29f56cb93d2373425da8402212c691699fb94c980b29f3",
    },
    "LRCX": {
        "kind": "rule",
        "spec": "F1_volstate|u0.35|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "3cbc3df2570faec783ba12fac405821f87ae81f3889c95b47969145cd8602ea6",
    },
    "LUMN": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "80161203c8edc83335a23ae324fda096bf73103515aed06d1117c4cd1df91d1e",
    },
    "MU": {
        "kind": "rule",
        "spec": "F1_volstate|u0.35|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "9c3d97883fb03b4d2abd7d4fe66934ba6c860e025452bb83c96ddee3b949d7a9",
    },
    "TWLO": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "71cf68101753d1f594d2f12e1de2174014df32534047c228ac8e74202eb939b6",
    },
}

SYMBOLS = sorted(FROZEN.keys())


# ---------------------------------------------------------------------------
# shared primitives - copied verbatim from src/features.py, src/models.py,
# src/gate.py, src/tournament.py. Do not "improve" these.
# ---------------------------------------------------------------------------
def _rma(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"],
                      (df["high"] - pc).abs(),
                      (df["low"] - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return _rma(true_range(df), n)


def adx_dmi(df: pd.DataFrame, n: int = 14):
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = _rma(true_range(df), n)
    pdi = 100.0 * _rma(pd.Series(plus_dm, index=df.index), n) / (tr + EPS)
    mdi = 100.0 * _rma(pd.Series(minus_dm, index=df.index), n) / (tr + EPS)
    dx = 100.0 * (pdi - mdi).abs() / (pdi + mdi + EPS)
    return _rma(dx, n), pdi, mdi


def slope(s: pd.Series, n: int) -> pd.Series:
    """Causal least-squares slope over the trailing n bars, normalised by price."""
    x = np.arange(n, dtype=float)
    x -= x.mean()
    denom = float(np.dot(x, x))

    def _f(y):
        return float(np.dot(y, x)) / denom

    return s.rolling(n, min_periods=n).apply(_f, raw=True) / (s.abs() + EPS)


def _bars_since(close: pd.Series, extreme: pd.Series) -> pd.Series:
    out = np.full(len(close), np.nan)
    cnt = np.nan
    cv, ev = close.to_numpy(float), extreme.to_numpy(float)
    for i in range(len(cv)):
        if np.isnan(ev[i]):
            continue
        if cv[i] >= ev[i] - EPS:
            cnt = 0
        elif not np.isnan(cnt):
            cnt += 1
        out[i] = cnt
    return pd.Series(out, index=close.index)


# ---------------------------------------------------------------------------
# feature blocks (only the columns the frozen rules read)
# ---------------------------------------------------------------------------
def statistical_block(df: pd.DataFrame) -> pd.DataFrame:
    """dd_252, du_252, time_since_hi."""
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    run_max = c.rolling(252, min_periods=60).max()
    f["dd_252"] = c / (run_max + EPS) - 1.0
    f["time_since_hi"] = _bars_since(c, run_max)
    run_min = c.rolling(252, min_periods=60).min()
    f["du_252"] = c / (run_min + EPS) - 1.0
    return f


def structure_block(df: pd.DataFrame) -> pd.DataFrame:
    """dist_hh55, dist_ll55, bars_since_ll20."""
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    h = pd.Series(df["high"], index=df.index)
    l = pd.Series(df["low"], index=df.index)
    f["hh55"] = h.rolling(55, min_periods=55).max()
    f["ll55"] = l.rolling(55, min_periods=55).min()
    f["ll20"] = l.rolling(20, min_periods=20).min()
    f["dist_hh55"] = c / (f["hh55"] + EPS) - 1.0
    f["dist_ll55"] = c / (f["ll55"] + EPS) - 1.0
    f["bars_since_ll20"] = _bars_since(c, f["ll20"])
    return f


def regime_block(df: pd.DataFrame) -> pd.DataFrame:
    """vol_regime, adx_pct, adx_regime, trend_regime, chop20."""
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    a = atr(df, 14) / (c + EPS)
    f["vol_regime"] = a.rolling(252, min_periods=120).rank(pct=True)
    ad, _, _ = adx_dmi(df, 14)
    f["adx_regime"] = np.where(ad > 25, 1.0, 0.0)
    f["adx_pct"] = ad.rolling(252, min_periods=120).rank(pct=True)
    s50 = slope(c.rolling(50, min_periods=50).mean(), 20)
    f["trend_regime"] = np.where(s50.to_numpy() > 0, 1.0, -1.0)
    f["chop20"] = 100.0 * np.log10(
        (atr(df, 1).rolling(20, min_periods=20).sum() + EPS) /
        ((df["high"].rolling(20, min_periods=20).max() -
          df["low"].rolling(20, min_periods=20).min()) + EPS)) / np.log10(20)
    return f


def normalize_block(B: pd.DataFrame, mode: str = "rank", win: int = 252) -> pd.DataFrame:
    """Causal rolling normalisation. 'rank' uses only the trailing `win` bars."""
    if mode == "rank":
        return B.rolling(win, min_periods=max(30, win // 4)).rank(pct=True) - 0.5
    if mode == "z":
        m = B.rolling(win, min_periods=max(30, win // 4)).mean()
        s = B.rolling(win, min_periods=max(30, win // 4)).std(ddof=0)
        return (B - m) / (s + EPS)
    return B


# ---------------------------------------------------------------------------
# rule chip + state machines
# ---------------------------------------------------------------------------
def rule_score(X: pd.DataFrame, cfg: dict) -> np.ndarray:
    cols = [c for c, _ in cfg["terms"]]
    Z = normalize_block(X[cols], cfg.get("norm", "rank"), cfg.get("norm_win", 252))
    s = np.zeros(len(X))
    for c, w in cfg["terms"]:
        s = s + w * Z[c].to_numpy(float)
    denom = sum(abs(w) for _, w in cfg["terms"])
    return s / (denom + EPS)


def state_from_score(score: np.ndarray, enter_up: float, enter_dn: float,
                     exit_band: float = 0.0) -> np.ndarray:
    n = len(score)
    st = np.zeros(n, dtype=np.int8)
    cur = 0
    for i in range(n):
        s = score[i]
        if not np.isfinite(s):
            st[i] = cur
            continue
        if cur == 1:
            if s <= exit_band:
                cur = 0
        elif cur == -1:
            if s >= -exit_band:
                cur = 0
        if cur == 0:
            if s >= enter_up:
                cur = 1
            elif s <= -enter_dn:
                cur = -1
        st[i] = cur
    return st


def gate_dwell_state(df: pd.DataFrame, gate_n: int, dwell: int, band: float,
                     gate_type: str = "sma") -> np.ndarray:
    """Sign of a slow regime gate, with a minimum-dwell churn filter."""
    c = df["close"].to_numpy(float)
    n = len(c)
    if gate_type == "sma":
        g = pd.Series(c).rolling(gate_n, min_periods=gate_n).mean().to_numpy()
        want = np.where(c > g + band * g, 1,
                        np.where(c < g - band * g, -1, 0)).astype(np.int8)
    elif gate_type == "ratio":
        fast = max(2, gate_n // 4)
        f = pd.Series(c).rolling(fast, min_periods=fast).mean().to_numpy()
        s = pd.Series(c).rolling(gate_n, min_periods=gate_n).mean().to_numpy()
        d = f / (s + EPS) - 1.0
        want = np.where(d > band, 1, np.where(d < -band, -1, 0)).astype(np.int8)
    else:
        raise ValueError(gate_type)

    st = np.zeros(n, dtype=np.int8)
    cur = 0
    run_sign, run_len = 0, 0
    for i in range(n):
        w = want[i]
        if w == run_sign:
            run_len += 1
        else:
            run_sign, run_len = w, 1
        if cur == 0:
            if run_sign != 0 and run_len >= dwell:
                cur = int(run_sign)
        else:
            if run_sign == -cur and run_len >= dwell:
                cur = int(run_sign)
        st[i] = cur
    return st


def donchian_atr_state(df: pd.DataFrame, entry_n: int = 55, exit_atr: float = 3.0,
                       atr_n: int = 20, entry_atr: float = 0.0,
                       trail_atr: float | None = None) -> np.ndarray:
    """Turtle-style: long on a new entry_n-day high, short on a new low;
    exit on a trailing ATR stop."""
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)
    tr = np.maximum(h[1:] - l[1:],
                    np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
    atr_ = pd.Series(np.concatenate([[np.nan], tr])).ewm(
        alpha=1 / atr_n, adjust=False).mean().to_numpy()
    n = len(c)
    hh = pd.Series(h).rolling(entry_n, min_periods=entry_n).max().to_numpy()
    ll = pd.Series(l).rolling(entry_n, min_periods=entry_n).min().to_numpy()
    st = np.zeros(n, dtype=np.int8)
    cur, anchor = 0, np.nan
    ta = trail_atr if trail_atr is not None else exit_atr
    for i in range(n):
        if not np.isfinite(atr_[i]) or not np.isfinite(hh[i]):
            st[i] = cur
            continue
        req = entry_atr * atr_[i]
        if cur == 0:
            if c[i] >= hh[i] + req:
                cur, anchor = 1, c[i]
            elif c[i] <= ll[i] - req:
                cur, anchor = -1, c[i]
        elif cur == 1:
            anchor = max(anchor, c[i])
            if c[i] <= anchor - ta * atr_[i]:
                cur = 0
        else:
            anchor = min(anchor, c[i])
            if c[i] >= anchor + ta * atr_[i]:
                cur = 0
        st[i] = cur
    return st


# ---------------------------------------------------------------------------
BLOCKS = {"statistical": statistical_block,
          "structure": structure_block,
          "regime": regime_block}


def build_state(df: pd.DataFrame, sym: str) -> np.ndarray:
    """Full causal state path for a symbol using its frozen config."""
    cfg = FROZEN[sym]
    kind = cfg["kind"]
    if kind == "gate":
        return gate_dwell_state(df, gate_n=cfg["gate_n"], dwell=cfg["dwell"],
                                band=cfg["band"], gate_type=cfg["gate_type"])
    if kind == "donch":
        return donchian_atr_state(df, entry_n=cfg["entry_n"],
                                  exit_atr=cfg["exit_atr"],
                                  trail_atr=cfg["trail_atr"])
    X = BLOCKS[cfg.get("block", cfg.get("family", "statistical"))](df)
    sc = rule_score(X, cfg)
    return state_from_score(sc, cfg["enter"], cfg["enter"], cfg["exit_band"])
