"""
FROZEN STRATEGIES - self-contained, deployment copy.

This file reproduces exactly the pieces of the research code that the frozen
strategies use. It is deliberately dependency-light (numpy + pandas only) and
contains no research-only machinery.

DO NOT EDIT THESE DEFINITIONS. Each frozen configuration is identified by the
SHA-256 recorded in reports/batch3_freeze.json. Changing anything here changes the
emitted signal and invalidates the out-of-sample test that was run against it.

Semantics (identical to the research harness):
  state[t] in {+1 = BULLISH, -1 = BEARISH, 0 = NEUTRAL}
  state[t] depends only on bars <= t. It is a pure function of the price history,
  which is why the monitor can recompute the whole path every run and never needs
  to trust a stored position.

Contents
--------
  5 entries from batch 2 (ACI, ADBE, ADI, AI, ASTS) - carried over unchanged
  29 entries from batch 3 - generated from batch3_freeze.json

Strategy kinds present here:
  "rule"     weighted sum of causally normalised features -> hysteresis thresholds
             (statistical / structure / regime feature blocks)
  "gate"     sign of a slow regime gate with minimum dwell   (structural)
  "matrend"  dual-EMA regime + ATR catastrophe stop          (structural)
  "mahyst"   slow-MA position with a dead-band               (structural)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 1e-12

# ---------------------------------------------------------------------------
# Frozen configurations. Rule version: batch-freeze-v1.
# ---------------------------------------------------------------------------
FROZEN = {
    "ACI": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "e1fddf71e2f6d0c3046ac71c7a62b70699b1f135722bef485088d9322b10e986",
    },
    "ADBE": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.02,
        "sha256": "cf86f0dde1be7bd7a328d43de79a329808086664c391ab4c610ee89b33aff58b",
    },
    "ADI": {
        "kind": "gate",
        "spec": "gate_sma|n50|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 50,
        "dwell": 10,
        "band": 0.05,
        "sha256": "f9c44417aed1eee626c07fad9888070f94a9f6853a821eea4c1f169cfad88d76",
    },
    "AI": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.0",
        "family": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "7b3d8fdd3589e98cf7d162ae1399f17fd4f6c725c55fa5f9d965486469cb45f1",
    },
    "ASTS": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.0",
        "family": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "b601ff17877275b842c73e5635d7cf87f37c844b3c2d7bb1e0db9b986b8d9909",
    },
    "ATYR": {
        "kind": "gate",
        "spec": "gate_sma|n250|d0|b0.0",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 0,
        "band": 0.0,
        "sha256": "3151b8ec4891ef7130bca0b60ee7193e55834a0420c0f257d73ea1a0e27fa4d9",
    },
    "BYND": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "93dbfd8bf8f447fc6e0c00ea5421f4082c0e52e5dd797bbb20b0af5c5fd66e4a",
    },
    "C": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "0bfaecab2f6ffee0fa4f1b7f345269427db0a3951d707e970e4b75f264ad14a8",
    },
    "CAG": {
        "kind": "gate",
        "spec": "gate_sma|n100|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.05,
        "sha256": "0ce6062640cd34a3d67f7032feec226309523df8e3e3ebd985a6b7eeabdb17ba",
    },
    "CHTR": {
        "kind": "mahyst",
        "spec": "mahyst|f100|s250|b0.08",
        "fast": 100,
        "slow": 250,
        "band": 0.08,
        "sha256": "e91f91a680a82d648ea13b32d5c529817c9f4ebceff72762d2e7d4c59aa0aecb",
    },
    "CIEN": {
        "kind": "gate",
        "spec": "gate_sma|n50|d0|b0.05",
        "gate_type": "sma",
        "gate_n": 50,
        "dwell": 0,
        "band": 0.05,
        "sha256": "0063eeb07a97d8679124ec51d41fb89cd98e2e7636e6d509d5b5278208d08007",
    },
    "CNQ": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.0,
        "sha256": "fe31828d5779f9cc92c55114c58d271664cf87c551f1091e987b000c56893fe9",
    },
    "ENPH": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "4120da2f87b5700a9a435c453f60191621c67fddb29f2db238a4c0b2c2cce6ef",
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
        "sha256": "5e8cac3973ee500b07e553077e6684e88b475806a320e04538dac80650abc7df",
    },
    "FIS": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "e7a4ab0ee9cd4185c46a89e4123912b88077832b280a3872ecf74192ccb7ead9",
    },
    "FISV": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d10|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 10,
        "band": 0.0,
        "sha256": "400a088cc64bc8c59298abc3dbd46e00ac54e93cde1f945c78170596d879eaa9",
    },
    "GM": {
        "kind": "gate",
        "spec": "gate_sma|n200|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.05,
        "sha256": "1873d620914e9fbc29fce7bb85f0fab1a9055fa3a4681c04d183e15991f21259",
    },
    "IOVA": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "c939a106f5647f64f4fbe6fa2e8257bfacf389228bc82cd023efdea9cdd57479",
    },
    "IRM": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "1e35ad8bae38e1d1db6654e1dc4b15c1c3e00a968a7fc318d38d3517578bead2",
    },
    "JNJ": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d10|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 10,
        "band": 0.02,
        "sha256": "5268d7e07906c1fd5c3226175157271a04eca46778d82774bc53b87c80065fe9",
    },
    "LCID": {
        "kind": "gate",
        "spec": "gate_sma|n250|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 10,
        "band": 0.05,
        "sha256": "bf0dc4acfd0284eaccf2d2605cb2372f9cc3e71187361a60738bd17b31ea7642",
    },
    "MRVL": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "67a400b84853a293d12c8cbdd328ce4c50bf58bee5d1932b5490bc92663a452e",
    },
    "MS": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d10|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.02,
        "sha256": "bbcd96511a116148dd6d9e10c3962c754d0cc92a28e6ce90ab8b401fae8e7f8f",
    },
    "MT": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.02,
        "sha256": "5abdee9561251e8a2b7f9afaa6c785e5a1cf5e27fe32e21213bb69b5660b766a",
    },
    "NKE": {
        "kind": "gate",
        "spec": "gate_sma|n250|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 10,
        "band": 0.05,
        "sha256": "22fee8a78a6234949c6edbe4cbb3de2b2ac8ca80689ba663d49dd3d1202421f9",
    },
    "ON": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "sha256": "6fa6cf174958f3071aa7489e85ef413add0ae5754579315476bce0dd281d7f37",
    },
    "ORCL": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.1",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.1,
        "sha256": "8f7a816b515064b8e723ff7628fea29be1746fa54d2fc2f394b98abe4613042d",
    },
    "RGTI": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "sha256": "d974102318ddb0264af01dcaa8fb9b259d8bd828906a4e590c94ffadb458ac48",
    },
    "ROKU": {
        "kind": "gate",
        "spec": "gate_sma|n200|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.05,
        "sha256": "d306c4a2815251aacdd69282f7abcaa9dc53a291e1fe79edb25b8615d80dbc93",
    },
    "ROST": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.02,
        "sha256": "a092c8ac626a046bd3c3dd0b422a98df8260902fc7ef6d6070ed27c305cdd1db",
    },
    "SHEL": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d10|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 10,
        "band": 0.02,
        "sha256": "fe342c2b3c8adcbdda44701f641771ae28a2edb0704f3979a1a4f4f337173b34",
    },
    "SNAP": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d10|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 10,
        "band": 0.02,
        "sha256": "b01099158db90d5f908b71c9641520954cd39e850bcdda1feed7008da1fffe17",
    },
    "TTD": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "e5458cd7a28ae6bee15a0f4c600a98719132126a0f2e915ec6a9dc8b175d1f43",
    },
    "VOD": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "643d7dcb835c91e40e50d1e78e45213e10d79946d4675e51bdaab4475176669a",
    },
}

SYMBOLS = sorted(FROZEN.keys())


# ---------------------------------------------------------------------------
# shared primitives
# ---------------------------------------------------------------------------
def _ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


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
# feature blocks (only the columns the frozen rules actually read)
# ---------------------------------------------------------------------------
def statistical_block(df: pd.DataFrame) -> pd.DataFrame:
    """dd_252, du_252, time_since_hi - exactly as computed during research."""
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    run_max = c.rolling(252, min_periods=60).max()
    f["dd_252"] = c / (run_max + EPS) - 1.0
    f["time_since_hi"] = _bars_since(c, run_max)
    run_min = c.rolling(252, min_periods=60).min()
    f["du_252"] = c / (run_min + EPS) - 1.0
    return f


def structure_block(df: pd.DataFrame) -> pd.DataFrame:
    """dist_hh55, dist_ll55, bars_since_ll20 - rolling extremes only."""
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
    """vol_regime, adx_pct, trend_regime - causal rolling percentiles."""
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    a = atr(df, 14) / (c + EPS)
    f["vol_regime"] = a.rolling(252, min_periods=120).rank(pct=True)
    ad, _, _ = adx_dmi(df, 14)
    f["adx_pct"] = ad.rolling(252, min_periods=120).rank(pct=True)
    s50 = slope(c.rolling(50, min_periods=50).mean(), 20)
    f["trend_regime"] = np.where(s50.to_numpy() > 0, 1.0, -1.0)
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
# rule chips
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


# ---------------------------------------------------------------------------
# structural machines
# ---------------------------------------------------------------------------
def gate_dwell_state(df: pd.DataFrame, gate_n: int, dwell: int, band: float,
                     gate_type: str = "sma") -> np.ndarray:
    """Sign of a slow regime gate, with a minimum-dwell churn filter. No stop."""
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


def ma_trend_state(df: pd.DataFrame, fast: int = 20, slow: int = 100,
                   stop_atr: float = 4.0, atr_n: int = 20) -> np.ndarray:
    """Long while fast EMA > slow EMA, short below; exit only on an ATR stop."""
    c = df["close"].to_numpy(float)
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    fe = pd.Series(c).ewm(span=fast, adjust=False).mean().to_numpy()
    se = pd.Series(c).ewm(span=slow, adjust=False).mean().to_numpy()
    tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
    a = pd.Series(np.concatenate([[np.nan], tr])).ewm(
        alpha=1 / atr_n, adjust=False).mean().to_numpy()
    n = len(c)
    st = np.zeros(n, dtype=np.int8)
    cur, anchor = 0, np.nan
    for i in range(n):
        if not np.isfinite(a[i]) or not np.isfinite(se[i]):
            st[i] = cur
            continue
        want = 1 if fe[i] > se[i] else -1
        if cur == 0:
            cur, anchor = want, c[i]
        elif cur == 1:
            anchor = max(anchor, c[i])
            if c[i] <= anchor - stop_atr * a[i]:
                cur = 0
        else:
            anchor = min(anchor, c[i])
            if c[i] >= anchor + stop_atr * a[i]:
                cur = 0
        st[i] = cur
    return st


def hysteresis_ma_state(df: pd.DataFrame, fast: int = 50, slow: int = 200,
                        band: float = 0.0) -> np.ndarray:
    """Long above slow MA, short below, with a dead-band to suppress chop."""
    c = df["close"].to_numpy(float)
    s = pd.Series(c).rolling(slow, min_periods=slow).mean().to_numpy()
    st = np.zeros(len(c), dtype=np.int8)
    cur = 0
    for i in range(len(c)):
        if not np.isfinite(s[i]):
            continue
        d = c[i] / s[i] - 1.0
        if cur == 0:
            if d > band:
                cur = 1
            elif d < -band:
                cur = -1
        elif cur == 1 and d < -band:
            cur = -1
        elif cur == -1 and d > band:
            cur = 1
        st[i] = cur
    return st


# ---------------------------------------------------------------------------
BLOCKS = {"statistical": statistical_block,
          "structure": structure_block,
          "regime": regime_block}


def build_state(df: pd.DataFrame, sym: str) -> np.ndarray:
    """Return the full causal state path for a symbol using its frozen config."""
    cfg = FROZEN[sym]
    kind = cfg["kind"]
    if kind == "gate":
        return gate_dwell_state(df, gate_n=cfg["gate_n"], dwell=cfg["dwell"],
                                band=cfg["band"], gate_type=cfg["gate_type"])
    if kind == "matrend":
        return ma_trend_state(df, fast=cfg["fast"], slow=cfg["slow"],
                              stop_atr=cfg["stop_atr"])
    if kind == "mahyst":
        return hysteresis_ma_state(df, fast=cfg["fast"], slow=cfg["slow"],
                                   band=cfg["band"])
    X = BLOCKS[cfg.get("block", cfg.get("family", "statistical"))](df)
    sc = rule_score(X, cfg)
    return state_from_score(sc, cfg["enter"], cfg["enter"], cfg["exit_band"])
