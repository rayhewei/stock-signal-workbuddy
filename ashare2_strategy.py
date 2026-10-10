"""
FROZEN A-SHARE STRATEGIES - self-contained, deployment copy.

This file reproduces exactly the pieces of the research code that the frozen
strategies use. It is deliberately dependency-light (numpy + pandas only) and
contains no research-only machinery. It is fully independent of strategy.py (the US file) and of ashare_strategy.py (the 1-500 batch); nothing here is shared with either, so none of them can break another.

DO NOT EDIT THESE DEFINITIONS. Each frozen configuration is identified by the
SHA-256 recorded in reports/batchcn2_freeze.json. Changing anything here changes
the emitted signal and invalidates the out-of-sample test that was run against it.

Semantics (identical to the research harness):
  state[t] in {+1 = BULLISH, -1 = BEARISH, 0 = NEUTRAL}
  state[t] depends only on bars <= t. It is a pure function of the price history,
  which is why the monitor can recompute the whole path every run and never needs
  to trust a stored position.

Contents
--------
  40 entries, all from the second A-share batch (batchcn2, 成交额 501-1000 -> 431 analysed), generated from
  reports/batchcn2_freeze.json. Rule version: batch-freeze-v1.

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
    "SH600066": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.02,
        "sha256": "373347c8c79aaa7d7f626e8489f318e1d8801fb69dc9cd5a5323f824a3a2475b",
    },
    "SH600096": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.35|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "386ed0259bead494087faaf9f4c4aaabb8d2ee2325c4a7d0343bfb5e8fd06d02",
    },
    "SH600157": {
        "kind": "rule",
        "spec": "F3_chop|u0.35|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "d650f84d87e7ed0365968f3ef9e091aecefbcee6d8817ac054da3cb831b69524",
    },
    "SH600343": {
        "kind": "gate",
        "spec": "gate_sma|n100|d10|b0.0",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 10,
        "band": 0.0,
        "sha256": "4026bac0de585d8c87249e8efabaf00bdc3fe316da157a2c81743cbce69ae249",
    },
    "SH600426": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 0,
        "band": 0.02,
        "sha256": "0f91a69217a4de8688c252d1df380846e1fdce0c9bf8d5c74b0b2fdf052ca9bb",
    },
    "SH600588": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "d81997a1e22e53dad16cd34f8c445d4bd05f4e9064efd4296f59ef2a26cfc809",
    },
    "SH600613": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "f7b4c9d8c655747ed7757064ec1559dd9e7a609dd8128eed5998bc7c71bf2ba2",
    },
    "SH600617": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "05deed3e0e13b999248ed3c1a47851857f58a31745776b1e88f6153183fefcdd",
    },
    "SH600785": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.1",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.1,
        "sha256": "76d5681465a42df994709c2fb740f5d06506fae816ee1380965d1d9cde79818f",
    },
    "SH600967": {
        "kind": "donch",
        "spec": "donch|n100|t5.0",
        "entry_n": 100,
        "atr_mult": 5.0,
        "sha256": "3ab8878019fe132e8033618454ae07e2e199efca647060e7172a96366df3acc0",
    },
    "SH601126": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "aa638c45fccc01dcbf79672a5ff2c46065593405148c785c0d51eef508cf758b",
    },
    "SH601179": {
        "kind": "rule",
        "spec": "F3_chop|u0.35|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "c47db60979def6d6ff2f1cf41dfbcc1415faa4e5442bb50ecf23d316461c99c9",
    },
    "SH601918": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.5,
        "exit_band": 0.0,
        "sha256": "8ae9f446bdc0acd80de9f736aad80740ba67150a2792f8101a0d7a66c9f5322a",
    },
    "SH601991": {
        "kind": "gate",
        "spec": "gate_sma|n200|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.05,
        "sha256": "c54de3ef63cf73e94cc1c71794e962d48065d3cf22532d2ad06b4efb3d4eef8d",
    },
    "SH603260": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "d767efa0991617646023152a17042476514fda3d181e135143ef855fb8267f8e",
    },
    "SH603345": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "3ae5ce67585a7b4dbd361766907d5ead7aa08b250c3cf1b4e0e2ec26203e99f4",
    },
    "SH603619": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "1cb61553e17c8a0ad5a0160ecf213b139c5939708ba530047e402efb06de3ffe",
    },
    "SH605577": {
        "kind": "rule",
        "spec": "F1_volstate|u0.35|e0.2",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "sha256": "eb5873faeccf98bcb195f5e1ed04a64f689424a4a14a20735a5fd65d5a828e82",
    },
    "SH688020": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "bd94ec5ea1fab334abe960e57271214f1f84869c7a84480230f0c51b02d83ebc",
    },
    "SH688027": {
        "kind": "rule",
        "spec": "F1_volstate|u0.15|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "91a84ec47857e8f6866af0d7318bc6309f76b198eb024d6c7aef04b5590f323a",
    },
    "SH688090": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "6bab2c1999cb5c9b885f560b68ca9a8f169f4989032d92ba344120b259f66512",
    },
    "SH688127": {
        "kind": "gate",
        "spec": "gate_sma|n250|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 20,
        "band": 0.05,
        "sha256": "ba4ea4c9069a6d20a9d0666a51d54488079fb78e6c4100cf6f86ed56e7dae8d2",
    },
    "SH688257": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.15|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "3fae56f2f10456a8e84828625952e3687a686584ad568cbe7335ba5968e107ed",
    },
    "SH688268": {
        "kind": "gate",
        "spec": "gate_sma|n250|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 10,
        "band": 0.05,
        "sha256": "9b5eefad4646b0e6437f7ae5eaffb04f3d6f5cda139225fc383f06f1373ccab5",
    },
    "SH688308": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d10|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.02,
        "sha256": "7002638ba43d74ec64dac8d82eb61a1e0a0cc8e91a42027940cbee729854b188",
    },
    "SH688322": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "8128a1d4fdba484ed3d5d550519391b957a3c01f9b8a324614628b2c63af7f87",
    },
    "SH688368": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "63e29280c712f7982a9be7124d8bb96302b0f1f70ab9b3162fe718e64d4d31e0",
    },
    "SH688625": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.02,
        "sha256": "21e820574184791a831e0441cf3979684cb957c64491823648f818f4e6f7845e",
    },
    "SZ000519": {
        "kind": "matrend",
        "spec": "matrend|f10|s50|st8.0",
        "fast": 10,
        "slow": 50,
        "stop_atr": 8.0,
        "sha256": "0c820d863173b1ea08b84595045e64cb19f45a702a1f84e4498b42cca61cf70e",
    },
    "SZ002271": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "100b6f4efb84fd722d3e5ae3befa9d81ea61e0e3daa35e8d890c5c766b6718d2",
    },
    "SZ002429": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.1",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.1,
        "sha256": "f0ff54e4430f639778373eca1e472ad180167f3ece7ce19bf8a0d10156cd10c4",
    },
    "SZ002465": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "728558a9cc34f4956cf33edfbff27226d669944647a627abce64be78d20cb16f",
    },
    "SZ002552": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.1",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.1,
        "sha256": "2279d65d43443cded0664f16d44693b45b371c9f39c83835c2ad9f74aea1bda1",
    },
    "SZ300115": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.1",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.1,
        "sha256": "d675c9dffdd25b6b64fd4a24775cf56d459a5994e7539147d19326c1b3aae794",
    },
    "SZ300726": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.0,
        "sha256": "6fec393c58ca08b11af9a5c6c018dad671be43c515be96a966dacb298fb9c7fd",
    },
    "SZ300762": {
        "kind": "gate",
        "spec": "gate_sma|n200|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.05,
        "sha256": "6ccb1c6ac03615301da279e2be7eb003107e8e2851400dfb582398eb1179ba9c",
    },
    "SZ300975": {
        "kind": "gate",
        "spec": "gate_sma|n250|d5|b0.05",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 5,
        "band": 0.05,
        "sha256": "26c79eff70976ecf1843d95517878e24684bb2b509689ad41e7a2a33f94d5e6a",
    },
    "SZ301021": {
        "kind": "gate",
        "spec": "gate_sma|n150|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 150,
        "dwell": 10,
        "band": 0.05,
        "sha256": "ac6201721d426e0e99e34caf41f68f74075d03e614794504642a8aa139009b60",
    },
    "SZ301123": {
        "kind": "rule",
        "spec": "F3_chop|u0.35|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "505660aeb68754b9d34ad632dac66d11ad7a95cc174fe72ac8a5a6c820c053e0",
    },
    "SZ301200": {
        "kind": "donch",
        "spec": "donch|n100|t5.0",
        "entry_n": 100,
        "atr_mult": 5.0,
        "sha256": "79cbf97b41e3087cd9b5c3195d7753fa59eecc0a403c0a56f755dbd0183b45cb",
    },
}

SYMBOLS = sorted(FROZEN.keys())

# Chinese names are carried along purely so Slack messages can say something
# readable. They are metadata -- no strategy reads them.
NAMES = {
        "SH600066": "宇通客车",
        "SH600096": "云天化",
        "SH600157": "永泰能源",
        "SH600343": "航天动力",
        "SH600426": "华鲁恒升",
        "SH600588": "用友网络",
        "SH600613": "神奇制药",
        "SH600617": "国新能源",
        "SH600785": "新华百货",
        "SH600967": "内蒙一机",
        "SH601126": "四方股份",
        "SH601179": "中国西电",
        "SH601918": "新集能源",
        "SH601991": "大唐发电",
        "SH603260": "合盛硅业",
        "SH603345": "安井食品",
        "SH603619": "中曼石油",
        "SH605577": "龙版传媒",
        "SH688020": "方邦股份",
        "SH688027": "国盾量子",
        "SH688090": "瑞松科技",
        "SH688127": "蓝特光学",
        "SH688257": "新锐股份",
        "SH688268": "华特气体",
        "SH688308": "欧科亿",
        "SH688322": "奥比中光-W",
        "SH688368": "晶丰明源",
        "SH688625": "呈和科技",
        "SZ000519": "中兵红箭",
        "SZ002271": "东方雨虹",
        "SZ002429": "兆驰股份",
        "SZ002465": "海格通信",
        "SZ002552": "宝鼎科技",
        "SZ300115": "长盈精密",
        "SZ300726": "宏达电子",
        "SZ300762": "上海瀚讯",
        "SZ300975": "商络电子",
        "SZ301021": "英诺激光",
        "SZ301123": "奕东电子",
        "SZ301200": "大族数控"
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
