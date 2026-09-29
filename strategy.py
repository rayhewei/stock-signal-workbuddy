"""
FROZEN STRATEGIES — self-contained, deployment copy.

This file is a byte-for-byte behavioural copy of the pieces of the research code
that the five frozen strategies actually use. It is deliberately dependency-light
(numpy + pandas only) and contains NO research-only machinery.

DO NOT EDIT THESE DEFINITIONS. Each frozen configuration is identified by the
SHA-256 recorded in reports/batch_freeze.json. Changing anything here changes
the emitted signal and invalidates the out-of-sample test that was run against it.

Semantics (identical to the research harness):
  state[t] in {+1 = BULLISH, -1 = BEARISH, 0 = NEUTRAL}
  state[t] depends only on bars <= t. It is a pure function of the price history,
  which is why the monitor can recompute the whole path every run and never needs
  to trust a stored position.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 1e-12

# ---------------------------------------------------------------------------
# Frozen configurations.
# Copied from reports/batch_freeze.json (rule version batch-freeze-v1).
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
}

SYMBOLS = sorted(FROZEN.keys())


# ---------------------------------------------------------------------------
# feature primitives (only the three columns the frozen rule needs)
# ---------------------------------------------------------------------------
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


def statistical_block(df: pd.DataFrame) -> pd.DataFrame:
    """dd_252, du_252, time_since_hi — exactly as computed during research."""
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    run_max = c.rolling(252, min_periods=60).max()
    f["dd_252"] = c / (run_max + EPS) - 1.0
    f["time_since_hi"] = _bars_since(c, run_max)
    run_min = c.rolling(252, min_periods=60).min()
    f["du_252"] = c / (run_min + EPS) - 1.0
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


# ---------------------------------------------------------------------------
def build_state(df: pd.DataFrame, sym: str) -> np.ndarray:
    """Return the full causal state path for a symbol using its frozen config."""
    cfg = FROZEN[sym]
    if cfg["kind"] == "gate":
        return gate_dwell_state(df, gate_n=cfg["gate_n"], dwell=cfg["dwell"],
                                band=cfg["band"], gate_type=cfg["gate_type"])
    X = statistical_block(df)
    sc = rule_score(X, cfg)
    return state_from_score(sc, cfg["enter"], cfg["enter"], cfg["exit_band"])
