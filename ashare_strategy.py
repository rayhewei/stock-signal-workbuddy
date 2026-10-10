"""
FROZEN A-SHARE STRATEGIES - self-contained, deployment copy.

This file reproduces exactly the pieces of the research code that the frozen
strategies use. It is deliberately dependency-light (numpy + pandas only) and
contains no research-only machinery. It is fully independent of strategy.py (the US file) and of ashare2_strategy.py (the 501-1000 batch); nothing here is shared with either, so none of them can break another.

DO NOT EDIT THESE DEFINITIONS. Each frozen configuration is identified by the
SHA-256 recorded in reports/batchcn_freeze.json. Changing anything here changes
the emitted signal and invalidates the out-of-sample test that was run against it.

Semantics (identical to the research harness):
  state[t] in {+1 = BULLISH, -1 = BEARISH, 0 = NEUTRAL}
  state[t] depends only on bars <= t. It is a pure function of the price history,
  which is why the monitor can recompute the whole path every run and never needs
  to trust a stored position.

Contents
--------
  38 entries, all from the A-share batch (batchcn, 成交额前 500 -> 439 analysed), generated from
  reports/batchcn_freeze.json. Rule version: batch-freeze-v1.

Strategy kinds present here:
  "rule"     weighted sum of causally normalised features -> hysteresis thresholds
             (statistical / structure / regime / trend feature blocks)
  "gate"     sign of a slow regime gate with minimum dwell     (structural)
  "donch"    Donchian breakout with an ATR trailing stop       (structural)
  "matrend"  dual-EMA regime + ATR catastrophe stop            (structural)
  "mahyst"   slow-MA position with a dead-band                 (structural)

Prices are Tencent forward-adjusted (qfq) daily bars, which is what the research
ran on. The strategies are scale-invariant (every term is a ratio, a difference
of ratios, or a rolling rank), so a later re-adjustment of the qfq series does
not move the state path.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 1e-12

# ---------------------------------------------------------------------------
# Frozen configurations. Rule version: batch-freeze-v1.
# ---------------------------------------------------------------------------
FROZEN = {
    "SH600089": {
        "kind": "matrend",
        "spec": "matrend|f10|s50|st8.0",
        "fast": 10,
        "slow": 50,
        "stop_atr": 8.0,
        "sha256": "12e4dcef4bc0e31ef4c54cc3a19bff86e64ee38193b85932c2a63a6d99dc0d98",
    },
    "SH600105": {
        "kind": "rule",
        "spec": "A3_momentum|u0.15|e0.2",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("roc20", 1.0), ("roc60", 1.0), ("roc120", 1.0), ("mom_12_1", 1.0)],
        "enter": 0.15,
        "exit_band": 0.2,
        "sha256": "4bc863dda8eb1dc7c5a2754fa336bd012930f417b92e1378930822ba7601877c",
    },
    "SH600383": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "29673849c2c43a9cae1e4934be234d54e18440d01f88020aa07e3d100a81bd27",
    },
    "SH600585": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "76c7bf2b4382fe8a0b93abc758118699aa967695df7a1fef3e7d547595267f04",
    },
    "SH600667": {
        "kind": "rule",
        "spec": "F1_volstate|u0.35|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "1c5f542e5a74ecaf348660b58924fd172d02525b5399bfe2a016c870fd9bd396",
    },
    "SH601086": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "c96a1bd4df1acee39ad1ad8ee74100fff84f828bfb7febab11f494c8ebf1c38b",
    },
    "SH601208": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.02,
        "sha256": "1ee5731b2ac75644f740a2f200d56104204d69d2b3f95a3f93a39411879a709a",
    },
    "SH601218": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "sha256": "f7591015014af91e5c3b70bed65e804e4cfca56adbb35b15336454756feb2e83",
    },
    "SH603002": {
        "kind": "mahyst",
        "spec": "mahyst|f100|s250|b0.08",
        "fast": 100,
        "slow": 250,
        "band": 0.08,
        "sha256": "3edc18eb120b99294c616a955b9f3cf1cbe16b437d653322a6f380cd459a3c3c",
    },
    "SH603588": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.02,
        "sha256": "86200050b71e93f199dd3522218b4bbf5f36df49f4cb445d60fb1d8260ca7fbf",
    },
    "SH603618": {
        "kind": "donch",
        "spec": "donch|n100|t3.0",
        "entry_n": 100,
        "atr_mult": 3.0,
        "sha256": "e83bce48d9dad5ee4ab2504a21dfa57c85c30ec299781b798a3f343f13056831",
    },
    "SH603626": {
        "kind": "donch",
        "spec": "donch|n100|t3.0",
        "entry_n": 100,
        "atr_mult": 3.0,
        "sha256": "851d623726e995812ad6c05a91ac3a5147fbb46d0b81e345d653da340fd83056",
    },
    "SH603667": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "sha256": "b48d1c1bfcbd4a36e207efbbf25a04b174bba3af99376ca60f5852a03c66d0a4",
    },
    "SH603993": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "890ad5dd426fec9be449323830a716d624525e8455e2a0328145ccd911183e43",
    },
    "SH688120": {
        "kind": "gate",
        "spec": "gate_sma|n100|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.05,
        "sha256": "551512b452f716d7b0eb873584f5a0d7c83ea972e2d60e8f87ab3dde41af1fd1",
    },
    "SH688167": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.02,
        "sha256": "5abf7cc47a4f72f399a3816114a597e49407ddd69294425c911fbe27412203e9",
    },
    "SH688200": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.02,
        "sha256": "dae2652805a9056eb7e050f8cf7ae078e532dcc2ff88cc1378cb001e9e532f29",
    },
    "SH688202": {
        "kind": "gate",
        "spec": "gate_sma|n200|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.05,
        "sha256": "612d5831fef4cb779609354176f43a035a11acabe40d671e237d83b2978963d8",
    },
    "SH688256": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "5d6fb8956fd8c5787955b0ea1c4863489c61f25f1526731ced1c71d26d84464a",
    },
    "SH688300": {
        "kind": "gate",
        "spec": "gate_sma|n200|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.05,
        "sha256": "91651130fcf9b0fe29f04d5c4ee36fd1fa052f2ff7e21b38db765c8cfce48ec3",
    },
    "SH688519": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.0,
        "sha256": "66d45beb4cd955fbdfb97673baeb73a8ad8bef71985ad11d55ac832957dba749",
    },
    "SZ000002": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "4e13c6c7fce4af6914c8e41df0b8d1d391a0fd5c8c363c4233a22a895cd06a75",
    },
    "SZ000792": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.35|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "07fda24567cfccb4a68c003de59d5cc9cce6c582dbfc81e48db546ec5b971792",
    },
    "SZ000858": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st5.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 5.0,
        "sha256": "fe1b12feba6808fbb88b8b48965a33e0639176bd9d4a12c1b464779e1c30e28b",
    },
    "SZ002008": {
        "kind": "gate",
        "spec": "gate_sma|n250|d0|b0.05",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 0,
        "band": 0.05,
        "sha256": "dffe89b2a91cedc6034524fe2a409c2ca3f6ca2327b34e26cf86b875594f619e",
    },
    "SZ002142": {
        "kind": "gate",
        "spec": "gate_sma|n200|d0|b0.0",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.0,
        "sha256": "99a74f92044a1784633ce5040e4a5d84830841de774961c8b14b7bbf52b385cb",
    },
    "SZ002353": {
        "kind": "gate",
        "spec": "gate_sma|n200|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.05,
        "sha256": "f7e05bbacc73d1b5b48e6f1aef61a29adc92e3031cc59d1b9cb3b829d3ced133",
    },
    "SZ002371": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.02,
        "sha256": "2d6116fa55ce7bbbb42f0bee9038ec54ffb86cabd35e0bb4d10cfc96cf4b45ff",
    },
    "SZ002407": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.02,
        "sha256": "9e4d6056a72c913ea6a34391bd8be44b14a6db682e3636081b73e32416f3a9e8",
    },
    "SZ002821": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.0,
        "sha256": "ef26553e2c983f087933a64ba115c430b850ba8cad6cd217d269ed542004db4a",
    },
    "SZ002851": {
        "kind": "gate",
        "spec": "gate_sma|n200|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.05,
        "sha256": "f48d7ad462e298553000659bdccf5e8dcd7bac7587a61b80cf2789f9908dc967",
    },
    "SZ300209": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st8.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 8.0,
        "sha256": "01323d5946247d2b4082e1b4f609c5189f5fbf68326e4acba43824d3b66564bd",
    },
    "SZ300285": {
        "kind": "gate",
        "spec": "gate_sma|n100|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 10,
        "band": 0.05,
        "sha256": "2bc83a0faf1419e11d3d779b05a6ad4f3d05e2f858975b0262c919c207a439a7",
    },
    "SZ300438": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st8.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 8.0,
        "sha256": "ed5b08af4d5e4ba4a0b58c5638b55cb6a91ebee1b3afbc8695189af0f5e9ecb9",
    },
    "SZ300475": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "dc82de86fdc6a3439904216f05e94d1132f81ced25caa087d51851eeebfdc058",
    },
    "SZ300570": {
        "kind": "donch",
        "spec": "donch|n100|t2.0",
        "entry_n": 100,
        "atr_mult": 2.0,
        "sha256": "f2b1fe8f3660713485ada1d2b1df4944c7f579ee78459b1cd810e699ca0ee6e5",
    },
    "SZ301099": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.02,
        "sha256": "dc3b471ed579d45cd42adcfe3192c41e71c12cf98f0ca388dabb1c54690ccc1e",
    },
    "SZ301128": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "bea15c8a86cd82401e439933104d39a1db68ba86fa16bce3efd2dfe2f6cd5571",
    },
}

SYMBOLS = sorted(FROZEN.keys())

# Chinese names are carried along purely so Slack messages can say something
# readable. They are metadata -- no strategy reads them.
NAMES = {
        "SH600089": "特变电工",
        "SH600105": "永鼎股份",
        "SH600383": "金地集团",
        "SH600585": "海螺水泥",
        "SH600667": "太极实业",
        "SH601086": "国芳集团",
        "SH601208": "东材科技",
        "SH601218": "吉鑫科技",
        "SH603002": "宏昌电子",
        "SH603588": "高能环境",
        "SH603618": "杭电股份",
        "SH603626": "科森科技",
        "SH603667": "五洲新春",
        "SH603993": "洛阳钼业",
        "SH688120": "华海清科",
        "SH688167": "炬光科技",
        "SH688200": "华峰测控",
        "SH688202": "美迪西",
        "SH688256": "寒武纪",
        "SH688300": "联瑞新材",
        "SH688519": "南亚新材",
        "SZ000002": "万科Ａ",
        "SZ000792": "盐湖股份",
        "SZ000858": "五粮液",
        "SZ002008": "大族激光",
        "SZ002142": "宁波银行",
        "SZ002353": "杰瑞股份",
        "SZ002371": "北方华创",
        "SZ002407": "多氟多",
        "SZ002821": "凯莱英",
        "SZ002851": "麦格米特",
        "SZ300209": "行云科技",
        "SZ300285": "国瓷材料",
        "SZ300438": "鹏辉能源",
        "SZ300475": "香农芯创",
        "SZ300570": "太辰光",
        "SZ301099": "雅创电子",
        "SZ301128": "强瑞技术"
    }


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
    """Rolling extremes only - no pivots, nothing future-looking."""
    f = pd.DataFrame(index=df.index)
    h = pd.Series(df["high"], index=df.index)
    l = pd.Series(df["low"], index=df.index)
    c = pd.Series(df["close"], index=df.index)
    f["hh20"] = h.rolling(20, min_periods=20).max()
    f["hh55"] = h.rolling(55, min_periods=55).max()
    f["ll20"] = l.rolling(20, min_periods=20).min()
    f["ll55"] = l.rolling(55, min_periods=55).min()
    f["dist_hh20"] = c / (f["hh20"] + EPS) - 1.0
    f["dist_hh55"] = c / (f["hh55"] + EPS) - 1.0
    f["dist_ll55"] = c / (f["ll55"] + EPS) - 1.0
    f["new_hi20"] = (c >= f["hh20"]).astype(float)
    f["bars_since_ll20"] = _bars_since(c, f["ll20"])
    return f


def regime_block(df: pd.DataFrame) -> pd.DataFrame:
    """vol_regime, adx_regime, adx_pct, trend_regime, chop20 - causal rolling stats."""
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    a = atr(df, 14) / (c + EPS)
    f["vol_regime"] = a.rolling(252, min_periods=120).rank(pct=True)
    ad, _, _ = adx_dmi(df, 14)
    f["adx_regime"] = np.where(ad > 25, 1.0, 0.0)
    f["adx_pct"] = ad.rolling(252, min_periods=120).rank(pct=True)
    s50 = slope(c.rolling(50, min_periods=50).mean(), 20)
    f["trend_regime"] = np.where(s50.to_numpy() > 0, 1.0, -1.0)
    # choppiness: how much of the 20-bar range was eaten by single-bar true ranges.
    # atr(df, 1) is just the true range (alpha = 1 collapses the EMA to itself).
    rng = (df["high"].rolling(20, min_periods=20).max() -
           df["low"].rolling(20, min_periods=20).min())
    f["chop20"] = 100.0 * np.log10(
        (atr(df, 1).rolling(20, min_periods=20).sum() + EPS) /
        (rng + EPS)) / np.log10(20)
    return f


def trend_block(df: pd.DataFrame) -> pd.DataFrame:
    """Rate-of-change / momentum and MA-slope terms."""
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    for n in (20, 60, 120):
        f[f"roc{n}"] = c.pct_change(n)
    f["mom_12_1"] = c.shift(21) / c.shift(252) - 1.0
    f["sma20_slope"] = slope(c.rolling(20, min_periods=20).mean(), 10)
    f["sma50_slope"] = slope(c.rolling(50, min_periods=50).mean(), 20)
    f["sma200_slope"] = slope(c.rolling(200, min_periods=200).mean(), 40)
    f["sma20_accel"] = f["sma20_slope"].diff(5)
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


def donchian_atr_state(df: pd.DataFrame, entry_n: int = 55, atr_mult: float = 3.0,
                       atr_n: int = 20) -> np.ndarray:
    """Turtle-style breakout with a trailing ATR stop (no fixed-profit exit)."""
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)
    tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
    a = pd.Series(np.concatenate([[np.nan], tr])).ewm(
        alpha=1 / atr_n, adjust=False).mean().to_numpy()
    hh = pd.Series(h).rolling(entry_n, min_periods=entry_n).max().to_numpy()
    ll = pd.Series(l).rolling(entry_n, min_periods=entry_n).min().to_numpy()
    n = len(c)
    st = np.zeros(n, dtype=np.int8)
    cur, anchor = 0, np.nan
    for i in range(n):
        if not np.isfinite(a[i]) or not np.isfinite(hh[i]):
            st[i] = cur
            continue
        if cur == 0:
            if c[i] >= hh[i]:
                cur, anchor = 1, c[i]
            elif c[i] <= ll[i]:
                cur, anchor = -1, c[i]
        elif cur == 1:
            anchor = max(anchor, c[i])
            if c[i] <= anchor - atr_mult * a[i]:
                cur = 0
        else:
            anchor = min(anchor, c[i])
            if c[i] >= anchor + atr_mult * a[i]:
                cur = 0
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
          "regime": regime_block,
          "trend": trend_block}


def build_state(df: pd.DataFrame, sym: str) -> np.ndarray:
    """Return the full causal state path for a symbol using its frozen config."""
    cfg = FROZEN[sym]
    kind = cfg["kind"]
    if kind == "gate":
        return gate_dwell_state(df, gate_n=cfg["gate_n"], dwell=cfg["dwell"],
                                band=cfg["band"], gate_type=cfg["gate_type"])
    if kind == "donch":
        return donchian_atr_state(df, entry_n=cfg["entry_n"],
                                  atr_mult=cfg["atr_mult"])
    if kind == "matrend":
        return ma_trend_state(df, fast=cfg["fast"], slow=cfg["slow"],
                              stop_atr=cfg["stop_atr"])
    if kind == "mahyst":
        return hysteresis_ma_state(df, fast=cfg["fast"], slow=cfg["slow"],
                                   band=cfg["band"])
    X = BLOCKS[cfg.get("block", cfg.get("family", "statistical"))](df)
    sc = rule_score(X, cfg)
    return state_from_score(sc, cfg["enter"], cfg["enter"], cfg["exit_band"])
