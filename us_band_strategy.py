"""
FROZEN US STRATEGIES - FOUR-BAND MONITORING BOOK (deployment copy).

Scope
-----
The 196 US symbols that pass at least one of the four band
gates, out of the 526-name US batch (nge) that was screened. The gates are scoring clocks, not
position rules - each symbol keeps the config it was frozen with:

    X   11% first crossed within  1..5  bars   gate >90%
    M   15% first crossed within  1..15 bars   gate >90%
    A   15% first crossed within  1..21 bars   gate >80%
    B   15% first crossed within 22..33 bars   gate >80%

The bands are NOT mutually exclusive. 433 of the 947 monitored symbols pass more
than one; each symbol is watched on the strongest band it passes (X > M > A > B),
so a fast name is never judged on a slow clock.

Why the configs are untouched
-----------------------------
HORIZON below is the horizon the CONFIGS were frozen under (mx-freeze-v1, 21
bars), recorded in reports/batchnge_freeze.json. It is not a claim about the bands: a band changes
which legs count and at what speed, and the OOS test behind each band was run on
exactly this config. Re-freezing to make a band true would be a new experiment,
not a deployment.

Roster: reports/BAND_ROSTER.csv  (one row per symbol, all four bands)
Freeze: reports/batchnge_freeze.json

Semantics (identical to the research harness):
  state[t] in {+1 = BULLISH, -1 = BEARISH, 0 = NEUTRAL}
  state[t] depends only on bars <= t. It is a pure function of the price history,
  which is why the monitor can recompute the whole path every run and never needs
  to trust a stored position.

Strategy kinds present here:
  "rule"     weighted sum of causally normalised features -> hysteresis thresholds
             (structure / statistical / regime / volatility feature blocks)
  "gate"     sign of a slow regime gate with minimum dwell     (structural)
  "donch"    Donchian breakout with an ATR trailing stop       (structural)

Prices are US daily bars (Nasdaq API, split-adjusted), which is what the research ran on. The strategies are scale-invariant (every term is a ratio, a
difference of ratios, or a rolling rank), so a later re-adjustment of the series
does not move the state path.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 1e-12

# The horizon the CONFIGS were frozen under (mx-freeze-v1). Not a band window -
# see the four-band table above and band_profile.py.
HORIZON = 21          # trading bars
MOVE_THRESHOLD = 0.15

# ---------------------------------------------------------------------------
# Frozen configurations. Rule version: mx-freeze-v1 (horizon 21).
# ---------------------------------------------------------------------------
FROZEN = {
    "AAL": {
        "kind": "rule",
        "spec": "A3_momentum|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("roc20", 1.0), ("roc60", 1.0), ("roc120", 1.0), ("mom_12_1", 1.0)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "c75303fc4add527e9377f0e99706cc6c1c07996b341001203de85bc0c054270e",
    },
    "AAOI": {
        "kind": "gate",
        "spec": "gate_sma|n50|d10|b0.0",
        "gate_type": "sma",
        "gate_n": 50,
        "dwell": 10,
        "band": 0.0,
        "tier": 2,
        "sha256": "dec22ec0640365007415971cc7bbb0b3091efda4e32b59c5fd4bdcfa3a30b022",
    },
    "ABAT": {
        "kind": "donch",
        "spec": "donch|n20|t2.0",
        "entry_n": 20,
        "atr_mult": 2.0,
        "tier": 2,
        "sha256": "996f20ebc49c8642f9a67514bfc98917c20f52d71e84c5afd4f2b4356c4320e7",
    },
    "ABR": {
        "kind": "rule",
        "spec": "E2_trendsig|u0.35|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "z",
        "norm_win": 252,
        "terms": [("trend_t", 1.0), ("ret_mean20", 1.0), ("autocorr20", 0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "3528fd35a11ac0666c0a58e12cdddd768288eba6e6ba0108d5de286133ddc25f",
    },
    "ABT": {
        "kind": "rule",
        "spec": "I1_rs_spy|u0.25|e0.0",
        "family": "context",
        "block": "context",
        "norm": "z",
        "norm_win": 252,
        "terms": [("rs_spy20", 1.0), ("rs_spy60", 1.0), ("mkt_bull", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "aace6ea20dc4effcc6daff7a0c2bec0cbe0f2217506abfe60d75a6dead8840b9",
    },
    "ADI": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.5|e0.1",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.5,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "9e2ffc39eb6f22b8351de45055d3cbdd4d1e36345e32f3e1872a69225ae8399f",
    },
    "ADP": {
        "kind": "rule",
        "spec": "D3_volbreak|u0.15|e0.0",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("vol_rel20", 1.0), ("pv_conf", 1.0), ("vwt_mom", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "4d3e08aadbcdd11dcd0bfe9aea04369106e4ac4643edb3da6d426d61407a3f4c",
    },
    "AEM": {
        "kind": "gate",
        "spec": "gate_sma|n150|d0|b0.0",
        "gate_type": "sma",
        "gate_n": 150,
        "dwell": 0,
        "band": 0.0,
        "tier": 3,
        "sha256": "12c702d26044d2bbd6ddaafac1e8368532ede9a8d239cb181ee98fa9443f3e8d",
    },
    "AFRM": {
        "kind": "gate",
        "spec": "gate_sma|n100|d0|b0.05",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 0,
        "band": 0.05,
        "tier": 3,
        "sha256": "44ba488b5f62b46ee6f54dd7434143d5dd572f68f3cf8cc10db59ee8dbf5994c",
    },
    "AG": {
        "kind": "gate",
        "spec": "gate_sma|n150|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.05,
        "tier": 2,
        "sha256": "1668f44aa0c5c84dcf6baeb2264278784c1892e0c49d1b981e7663a89ffb7ca7",
    },
    "ALB": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d10|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 10,
        "band": 0.0,
        "tier": 3,
        "sha256": "908831bb1e2fe4a7449ed8cbff794450039c18d0743ea692e15fc3172a16bef2",
    },
    "ALT": {
        "kind": "gate",
        "spec": "gate_sma|n100|d20|b0.0",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "86af125ef7b920d9ec41ec0b86c4ec0ab1f3bba6d991995def3d710ed082f18a",
    },
    "AMBA": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d10|b0.0",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.0,
        "tier": 3,
        "sha256": "93773629f84b991d0e85fa36ecaa260fe83bf5f4bf1f4f3bad192f784a073977",
    },
    "AMC": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "589d40fcc5af69c6a6dd9dfa2c666539e8d8689aefa94571a02ce40233142507",
    },
    "AMD": {
        "kind": "rule",
        "spec": "C4_donchian|u0.25|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "2af9481ab6d6bc4c821c80492e333745e1a8e805e835250f13773c6d35769e61",
    },
    "AMGN": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d10|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 10,
        "band": 0.0,
        "tier": 3,
        "sha256": "233e3c064e187655a3927e97e454929eabd503a2bfeb676bbe0df2d636f11939",
    },
    "AMZN": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st3.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 3.0,
        "tier": 3,
        "sha256": "081bb333aaa87dce08c98c5db155a0f9c50c2e6f78cc2a39f3094d00cb8da3c1",
    },
    "ANF": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d0|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 0,
        "band": 0.0,
        "tier": 3,
        "sha256": "e9f24ab7713e3f94e9c2884e598979cebcd5ec007fce9519cf95ec9cbb48232e",
    },
    "ANVS": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "be0fc35e8218b15bc24f427ed784246280189dcf5313257bd9fb0dde9207ab34",
    },
    "APLD": {
        "kind": "rule",
        "spec": "C4_donchian|u0.25|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "a6bd18029bc044c4ba3f613bc11fd111c1b949ba2f87e58736fdf9316cfe4971",
    },
    "APP": {
        "kind": "rule",
        "spec": "A3_momentum|u0.15|e0.2",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("roc20", 1.0), ("roc60", 1.0), ("roc120", 1.0), ("mom_12_1", 1.0)],
        "enter": 0.15,
        "exit_band": 0.2,
        "tier": 2,
        "sha256": "3c42e670b3ac6a43b17c0a60434a893596c32d769e929139a87f99e628721183",
    },
    "AR": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.02,
        "tier": 3,
        "sha256": "45627142b898145fc09d7fe1e24ffb6d2b243a9e3885f7e0cb66e6f78cc000e5",
    },
    "ASO": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "3f46801f228e6a1c7ee6e14c8d304956756386076286d922017127f583160a67",
    },
    "ASST": {
        "kind": "rule",
        "spec": "B1_bollinger|u0.35|e0.0",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("bb_pctb", 1.0), ("bb_bw_rank", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "8ba14b0139959fc97ef40874182f48e86e6eb32e06f5f4d21f84e77e81be7d45",
    },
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
    "AUR": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "a37147697c4fe159d843a5ae11d6419145041f2f620bf3f0cb95f6d462faf8d8",
    },
    "AVAV": {
        "kind": "rule",
        "spec": "E2_trendsig|u0.5|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "z",
        "norm_win": 252,
        "terms": [("trend_t", 1.0), ("ret_mean20", 1.0), ("autocorr20", 0.5)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "bbb4e63d4a3079c839472335cafa507254603cb5fbbe778c2347cc3adff580ad",
    },
    "BAX": {
        "kind": "rule",
        "spec": "D1_obv|u0.5|e0.1",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("obv_slope", 1.0), ("ad_slope", 1.0)],
        "enter": 0.5,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "9e052fd3befcb46420d6688902042be85671ed3416a77e15ed67f5f338c48606",
    },
    "BB": {
        "kind": "rule",
        "spec": "D1_obv|u0.25|e0.1",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("obv_slope", 1.0), ("ad_slope", 1.0)],
        "enter": 0.25,
        "exit_band": 0.1,
        "tier": 2,
        "sha256": "e3c44275ed66792d8292760e5571e989628faa2d333404df2a6fed266bd50c16",
    },
    "BBWI": {
        "kind": "rule",
        "spec": "B2_vol_regime|u0.35|e0.1",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("hvol_ratio", -0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "55df59a228457bc5442f13a58be7e6b9b14ba51fedaee40ee5507071b51195b4",
    },
    "BHC": {
        "kind": "gate",
        "spec": "gate_sma|n100|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.05,
        "tier": 3,
        "sha256": "c884369075139ac14369aa8136054ef14b1571d5f6916abf88debd6520e3091c",
    },
    "BIIB": {
        "kind": "rule",
        "spec": "A1_ma_stack|u0.15|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_dist", 1.0), ("sma50_dist", 1.0), ("sma200_dist", 1.0), ("ema20_50", 1.0), ("ema50_200", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "b444e37d1ec4c62dbbb69fd21dd3a915a03ed7509329bbeb31369edcbf512973",
    },
    "BILI": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.1",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.1,
        "tier": 2,
        "sha256": "abce548e460b7cf537a80475393f597964b20c88c46076d4a064d7169ca18dca",
    },
    "BILL": {
        "kind": "rule",
        "spec": "C3_regression|u0.5|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.5,
        "exit_band": 0.2,
        "tier": 2,
        "sha256": "2f8736f4a2a16b6ab9b6ab502aa5787bc786dc6dd60caba61ca3feedc5169d1f",
    },
    "BMY": {
        "kind": "rule",
        "spec": "C3_regression|u0.15|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "6e674c66f5b9b67cd9cf859c2c3f0cb6b52cadb293f8a0e334e5e543818bef99",
    },
    "BSX": {
        "kind": "rule",
        "spec": "E1_zscore|u0.5|e0.2",
        "family": "statistical",
        "block": "statistical",
        "norm": "raw",
        "norm_win": 252,
        "terms": [("z_60", 1.0), ("z_20", 0.5)],
        "enter": 0.5,
        "exit_band": 0.2,
        "tier": 3,
        "sha256": "1abc1b836deffdfcd81c61667b0b56f818e4db441bba36be9f453dd95bba53c9",
    },
    "BTU": {
        "kind": "gate",
        "spec": "gate_sma|n100|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.05,
        "tier": 3,
        "sha256": "b977a5a1b49b54a634c3ec432dc76133e01e4bbb7f34c4850a22674074b7223b",
    },
    "BUD": {
        "kind": "donch",
        "spec": "donch|n20|t5.0",
        "entry_n": 20,
        "atr_mult": 5.0,
        "tier": 2,
        "sha256": "e6b83701aff948d8aa832d2332751b05b09dd794b9a910741e7303e90fa992fc",
    },
    "BURL": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st5.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 5.0,
        "tier": 3,
        "sha256": "7e21f6a85d6f9a7600367e6c885866360285c610a77001ba35725e79ec42c0a4",
    },
    "CAH": {
        "kind": "matrend",
        "spec": "matrend|f10|s50|st3.0",
        "fast": 10,
        "slow": 50,
        "stop_atr": 3.0,
        "tier": 3,
        "sha256": "f85b0295396aba3714843ad4b8462ca4d858587049456d72a5ea3d0a000c2a95",
    },
    "CAR": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "59b522f9d8c34db250aeda119cb54264de9bdc594837ab87dd1c06f894c37c43",
    },
    "CAT": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d5|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 5,
        "band": 0.02,
        "tier": 3,
        "sha256": "67400908fd10125e71907aaedd58caf036858a8ccbe53b1d330bcc6d3e3c0c97",
    },
    "CC": {
        "kind": "rule",
        "spec": "C4_donchian|u0.25|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.25,
        "exit_band": 0.2,
        "tier": 3,
        "sha256": "e7b40887a0daf26ab1d0237ffe9f524b1b523735a9731204f52fa1cfee6bd19b",
    },
    "CDNS": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.35|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "e316fba14642f80ca22c616dfd79dbe6cb5d8432c1f4859228c4a1127d218121",
    },
    "CELH": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.15|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "66cd0e74df19a8f745a9fd4cc0d0d629190e38d41caa6f1dd7ea2498425c3717",
    },
    "CF": {
        "kind": "gate",
        "spec": "gate_ratio|n50|d10|b0.0",
        "gate_type": "ratio",
        "gate_n": 50,
        "dwell": 10,
        "band": 0.0,
        "tier": 3,
        "sha256": "4e40c1aeee61dafdfaa758ae927f69acd69cee5ea7bd932d3b36a4cb58f2edc7",
    },
    "CHTR": {
        "kind": "rule",
        "spec": "A3_momentum|u0.15|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("roc20", 1.0), ("roc60", 1.0), ("roc120", 1.0), ("mom_12_1", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "55d5ace4f1e9b74230b4226d1b21125bcbafb5c4714bc57aec12c41c775e1745",
    },
    "CHWY": {
        "kind": "rule",
        "spec": "A1_ma_stack|u0.15|e0.1",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_dist", 1.0), ("sma50_dist", 1.0), ("sma200_dist", 1.0), ("ema20_50", 1.0), ("ema50_200", 1.0)],
        "enter": 0.15,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "6dc91dda1698dcd9be5de6bb6c85d8625eec7994cce77df24d952fe5d37cbeab",
    },
    "CIEN": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "f85d57780871934f9ed2f2de251f27eb6b3554197f74a596dfe612482e7faf52",
    },
    "CL": {
        "kind": "rule",
        "spec": "D3_volbreak|u0.15|e0.0",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("vol_rel20", 1.0), ("pv_conf", 1.0), ("vwt_mom", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "fe49f0b93877fe50f3dda241015e659999194b38d79caf3e93eda8ee0ab0aa7c",
    },
    "CLOV": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.02,
        "tier": 2,
        "sha256": "81bef00388db701ad1095d1cbc98b1834a826a47668639c5901cfe16b0f8785c",
    },
    "CLSK": {
        "kind": "rule",
        "spec": "D1_obv|u0.35|e0.0",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("obv_slope", 1.0), ("ad_slope", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "6e1b376ff7318d5dc90fa12bc8ed8f104fe88b5cdf7b8410999e915d46cc0f9b",
    },
    "CMG": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d5|b0.0",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 5,
        "band": 0.0,
        "tier": 3,
        "sha256": "41932c2b869559c96e6e367d7680c4fbb294a594865ace22afffd028ee9bc92a",
    },
    "CNC": {
        "kind": "rule",
        "spec": "A3_momentum|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("roc20", 1.0), ("roc60", 1.0), ("roc120", 1.0), ("mom_12_1", 1.0)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "d233a87c1aec81e7428c17f294cef8cab2b981410b4e51be9340b316a5af1f0c",
    },
    "COF": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st3.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 3.0,
        "tier": 3,
        "sha256": "1637f275c8e90b77d04f4e8e928d26b15318ebb46d41f2325813b0ee08bec718",
    },
    "CONL": {
        "kind": "rule",
        "spec": "A3_momentum|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("roc20", 1.0), ("roc60", 1.0), ("roc120", 1.0), ("mom_12_1", 1.0)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "c7ec30f41b47df547393ab081038c3044fe50d38e22ebb9c6e0eeb792538c1a1",
    },
    "CPB": {
        "kind": "rule",
        "spec": "D3_volbreak|u0.15|e0.1",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("vol_rel20", 1.0), ("pv_conf", 1.0), ("vwt_mom", 1.0)],
        "enter": 0.15,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "7b45f590b5cadcf07716fd631069c646469997346ff64d43d857346bee8ec555",
    },
    "CRM": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "67d9ed8e7878f793430793699a25be8400cfbef6a9d273fdb70482a2bf405c1b",
    },
    "CSCO": {
        "kind": "rule",
        "spec": "D3_volbreak|u0.15|e0.2",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("vol_rel20", 1.0), ("pv_conf", 1.0), ("vwt_mom", 1.0)],
        "enter": 0.15,
        "exit_band": 0.2,
        "tier": 3,
        "sha256": "cd05a4af876fc118471211fd747df0c6e9260b8b0bf2456a111859565386eef7",
    },
    "CSIQ": {
        "kind": "rule",
        "spec": "B2_vol_regime|u0.35|e0.1",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("hvol_ratio", -0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "dea9fa6dd0419a2f32bf376222aa14c582a6f6f6a2310f75d66f14f74ea0809b",
    },
    "CVS": {
        "kind": "gate",
        "spec": "gate_sma|n250|d0|b0.0",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 0,
        "band": 0.0,
        "tier": 3,
        "sha256": "b1eae15615547cde1968ba34510f1cf59f0fdf84fe2383c93993e79401c4102b",
    },
    "CZR": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st5.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 5.0,
        "tier": 3,
        "sha256": "0d50d8d814162b926d04977ed5c0c93a204725e0f9655e6af7318f093f6137d0",
    },
    "DDD": {
        "kind": "gate",
        "spec": "gate_ratio|n50|d5|b0.02",
        "gate_type": "ratio",
        "gate_n": 50,
        "dwell": 5,
        "band": 0.02,
        "tier": 3,
        "sha256": "4b5ddf0cbbdb4fec86d1b7f9082b3f30b4b83d56a2dabd3358ecb856f465ff94",
    },
    "DELL": {
        "kind": "rule",
        "spec": "E2_trendsig|u0.5|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "z",
        "norm_win": 252,
        "terms": [("trend_t", 1.0), ("ret_mean20", 1.0), ("autocorr20", 0.5)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "a52c3e35453847b6bcd7a3462570906b359b19f243c2c8cc306ce4803b858d3e",
    },
    "DKNG": {
        "kind": "mahyst",
        "spec": "mahyst|f20|s100|b0.03",
        "fast": 20,
        "slow": 100,
        "band": 0.03,
        "tier": 3,
        "sha256": "06ad2ee997451a1efdb5f6daa85eeb718aa485e385c06c73e080738ce939cbe8",
    },
    "DKS": {
        "kind": "rule",
        "spec": "E2_trendsig|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "z",
        "norm_win": 252,
        "terms": [("trend_t", 1.0), ("ret_mean20", 1.0), ("autocorr20", 0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "562031a9a6c83ab3ff25d946b2f09da48e89ec0f8b2988417f7584f65a2467f9",
    },
    "DNN": {
        "kind": "rule",
        "spec": "C3_regression|u0.15|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "7f959dd750a365c922de6de9d2c7a7834c49705b2a72c7936bb94520908be462",
    },
    "DOCU": {
        "kind": "rule",
        "spec": "B2_vol_regime|u0.35|e0.0",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("hvol_ratio", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "c5f0ee2b3724454e7f36d41d9cacae9505599db2edece2deda25d4e9df9da5de",
    },
    "DOW": {
        "kind": "rule",
        "spec": "F1_volstate|u0.15|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "a23e7c0db06067aa000cb5f09f0ccd2f387016a1e3a7ac337427d162031a3155",
    },
    "DVN": {
        "kind": "gate",
        "spec": "gate_ratio|n50|d10|b0.0",
        "gate_type": "ratio",
        "gate_n": 50,
        "dwell": 10,
        "band": 0.0,
        "tier": 3,
        "sha256": "81109740c02008d46b5cdbc0df80e17bc25f57ea32ee652de089a99ab54d86d5",
    },
    "EH": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.2",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.2,
        "tier": 2,
        "sha256": "7172e822d7e7e9bcd22c55d1cdb37a896f761d79187e33146d3e8eb373384108",
    },
    "EMR": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d0|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 0,
        "band": 0.0,
        "tier": 3,
        "sha256": "a9b9d434e470d272cd44f3e6b18f548a671d8f373065746df7977fc40fc525c1",
    },
    "ENPH": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 0,
        "band": 0.02,
        "tier": 2,
        "sha256": "b1ed0c1e978872cb7df7bce63fdc70249c648d235ddf0936f818bfbe16bc03e5",
    },
    "EOG": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d0|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 0,
        "band": 0.0,
        "tier": 3,
        "sha256": "e79de497a37f56a0f5c2110313dd8b8064af82d7aba93c63199e5a4a34b2361a",
    },
    "EOSE": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st5.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 5.0,
        "tier": 2,
        "sha256": "71ca26a5679954a07d29632a0275006161d0b12b3021b002487e3a6d6b503ebf",
    },
    "ETSY": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d5|b0.0",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 5,
        "band": 0.0,
        "tier": 3,
        "sha256": "82f281f780b5ef3d092daa0e21a3750481a510bc8d7564d0d1c422737b4bbfe9",
    },
    "FCEL": {
        "kind": "gate",
        "spec": "gate_sma|n150|d0|b0.0",
        "gate_type": "sma",
        "gate_n": 150,
        "dwell": 0,
        "band": 0.0,
        "tier": 2,
        "sha256": "66e8edde573ee8a711c455e47f4ceb8e55b3f1a60bbaa01974f1ee193d2e9548",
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
    "FISV": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "9022eb6174e037fbf5f24e58992867a5d28428629f31df8b3cb36dcfad7a6feb",
    },
    "FOXA": {
        "kind": "rule",
        "spec": "A1_ma_stack|u0.15|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_dist", 1.0), ("sma50_dist", 1.0), ("sma200_dist", 1.0), ("ema20_50", 1.0), ("ema50_200", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "902a1d89e4f6eaff5a2e863824963e632767f71e2045b9360dbc2333f1cb474a",
    },
    "FSLY": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d10|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 10,
        "band": 0.02,
        "tier": 3,
        "sha256": "f09f81f009fe9a8e8cb4504090479d5a4e2a5502d28e7f3987bb35f55670f305",
    },
    "GE": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st5.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 5.0,
        "tier": 3,
        "sha256": "82be3f40604240ba227629f3762df22fbcdef10efd3549d7d12b10d4d6d03347",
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
    "GLW": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "f14b946b9d19ce03e6d3ab3aba878fc205158bcbd43f9b9f7ea3c1025752511a",
    },
    "GME": {
        "kind": "rule",
        "spec": "C1_breakout|u0.25|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "807f3ba21eb8431a9909971e0f422aef06cdd903769445a2c220335afa90e4cc",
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
    "GSK": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d10|b0.0",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.0,
        "tier": 3,
        "sha256": "6ee13b14e51e56f4c2426100ef2c668db0e9b627a224a12ccf81b3895ee2ff61",
    },
    "HLF": {
        "kind": "rule",
        "spec": "B4_expansion|u0.35|e0.0",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("range_expansion", 1.0), ("atr_norm_slope", -0.5), ("bb_bw_slope", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "50adc037e05349f4685665a8367cfa42f5ab429baf89362184889b252f20d104",
    },
    "HOG": {
        "kind": "rule",
        "spec": "D1_obv|u0.25|e0.0",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("obv_slope", 1.0), ("ad_slope", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "27db7e6b982db1552d057cc98b39ecda653e1e3d9ac8c842b8c0f341af6607a2",
    },
    "HOOD": {
        "kind": "rule",
        "spec": "C3_regression|u0.5|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.5,
        "exit_band": 0.2,
        "tier": 2,
        "sha256": "e17da8a4b69d4991a0d3be87e17e938391045f19dd6558334d6a79148ef0cb78",
    },
    "HPE": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.15|e0.2",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.15,
        "exit_band": 0.2,
        "tier": 3,
        "sha256": "963db2b435c44403fd90eb7844e086fe34077061b50fc2944ba1235280a1f512",
    },
    "HPQ": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.02,
        "tier": 3,
        "sha256": "4bc5bb32226382694f0d1b95ac8a35c53ac2226be83e484e4a3afa37352b7ae9",
    },
    "HTZ": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "8cce9c9ac6a351acfc3af756215cd96aec861e66e3a1514a009d3f77ba46466d",
    },
    "HUT": {
        "kind": "rule",
        "spec": "C3_regression|u0.5|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.5,
        "exit_band": 0.2,
        "tier": 2,
        "sha256": "98528a2e62b3651ea73de4c0368e683ca33c9792698e3357c5cec46cc572b315",
    },
    "HWM": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st3.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 3.0,
        "tier": 3,
        "sha256": "2a93e2402706dafa859871d362787772a1be301d0c6eb0135a05a266cb2cfd28",
    },
    "IBM": {
        "kind": "rule",
        "spec": "E2_trendsig|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "z",
        "norm_win": 252,
        "terms": [("trend_t", 1.0), ("ret_mean20", 1.0), ("autocorr20", 0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "d34d40f379c8e7633393b1db79923f2f6096ccdf68c90789b5646b2c2de2c4c8",
    },
    "INO": {
        "kind": "rule",
        "spec": "C4_donchian|u0.25|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.25,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "6d4331a2f531eca61dfd49a8968f4df0525af49fd8420b22045fef491e5a6cde",
    },
    "INTC": {
        "kind": "rule",
        "spec": "F3_chop|u0.35|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "c5601ef2b13cb65e21ae70752682308f9e85eb2a14bd184cfa8623b88944dccb",
    },
    "IOVA": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st8.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 8.0,
        "tier": 2,
        "sha256": "d881c95ff1fafe01914bc37209c86ded31633724af761117ff58b8ad96947013",
    },
    "IP": {
        "kind": "gate",
        "spec": "gate_ratio|n50|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 50,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "30a2f46cddca6bf8b8c39e32a8aa9e6ee0544e3225d105e4f8bc2e5264410e8e",
    },
    "JMIA": {
        "kind": "rule",
        "spec": "C1_breakout|u0.25|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "83874576234e9575bd87df187a20af0f764794cffc4de4ebc265e83a1df672cb",
    },
    "KOPN": {
        "kind": "gate",
        "spec": "gate_ratio|n50|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 50,
        "dwell": 0,
        "band": 0.02,
        "tier": 3,
        "sha256": "672c6f7bae311873ca9355bf78871123d9c458d8a373712471cb907fea4d2244",
    },
    "KR": {
        "kind": "rule",
        "spec": "D3_volbreak|u0.15|e0.2",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("vol_rel20", 1.0), ("pv_conf", 1.0), ("vwt_mom", 1.0)],
        "enter": 0.15,
        "exit_band": 0.2,
        "tier": 3,
        "sha256": "9183699bc4fa4a93f89b194f9ea149d5bfeb925032059431bf96aa46febe3464",
    },
    "KTOS": {
        "kind": "matrend",
        "spec": "matrend|f10|s50|st5.0",
        "fast": 10,
        "slow": 50,
        "stop_atr": 5.0,
        "tier": 3,
        "sha256": "59a5b8b6f68fab06ae3230817193440753a81355f0134d24664e638ff31a1725",
    },
    "LAC": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 0,
        "band": 0.02,
        "tier": 2,
        "sha256": "2fec3e38d052cf6e0237ee7fb8b4f0638d549fd0d8bac6aa3de961a10c462ee2",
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
    "LEVI": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d0|b0.0",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 0,
        "band": 0.0,
        "tier": 2,
        "sha256": "61f95ae6f91f9c00a6ff0ae11db85ceb23efad1201605a1c3697f34427bc7590",
    },
    "LHX": {
        "kind": "matrend",
        "spec": "matrend|f10|s50|st5.0",
        "fast": 10,
        "slow": 50,
        "stop_atr": 5.0,
        "tier": 3,
        "sha256": "5d2159ce705c05b1ae045b5f9a281ca0ccdb2cf691051c0910d5160896d31679",
    },
    "LI": {
        "kind": "rule",
        "spec": "B2_vol_regime|u0.35|e0.0",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("hvol_ratio", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "0309acf9029d95020a67622e65ad6597a3ef687c1986017987a5107c4fc6d6c6",
    },
    "LITE": {
        "kind": "rule",
        "spec": "C3_regression|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "fd3fe16a2ba6df09d2673cb5ee5e75a163558d4eb09a7805f92f7a5cae1d7964",
    },
    "LLY": {
        "kind": "rule",
        "spec": "A3_momentum|u0.25|e0.1",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("roc20", 1.0), ("roc60", 1.0), ("roc120", 1.0), ("mom_12_1", 1.0)],
        "enter": 0.25,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "c984c0cb9d2ba247f46bf5168246190911421da56d674e790f442fe14387d811",
    },
    "LMND": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 2,
        "sha256": "d12ed9beb3379e78921530f64d7395f995144d088c83504e836cf3d5892934c9",
    },
    "LMT": {
        "kind": "rule",
        "spec": "D3_volbreak|u0.15|e0.2",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("vol_rel20", 1.0), ("pv_conf", 1.0), ("vwt_mom", 1.0)],
        "enter": 0.15,
        "exit_band": 0.2,
        "tier": 3,
        "sha256": "155c54b334ee191e3de24d4b90ea657fa7fe73b4926b417d98cc47776ff36ea2",
    },
    "LNG": {
        "kind": "gate",
        "spec": "gate_sma|n200|d0|b0.0",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.0,
        "tier": 3,
        "sha256": "0b2725719f3731d1d0f23d5ae568c284ad0e2def8debd49b92a3deb4d408bf0c",
    },
    "LQDA": {
        "kind": "rule",
        "spec": "B4_expansion|u0.35|e0.0",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("range_expansion", 1.0), ("atr_norm_slope", -0.5), ("bb_bw_slope", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "e641c4a1ebc978b6164e86f7198628d79b3eff92840ea929b4cb8c983e9bac8f",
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
    "LVS": {
        "kind": "rule",
        "spec": "A6_full_trend|u0.35|e0.1",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma50_dist", 1.0), ("sma200_dist", 1.0), ("sma50_slope", 1.0), ("roc60", 1.0), ("macd_hist", 0.5), ("di_diff", 0.5), ("aroon_osc", 0.5), ("trend_persist", 0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "641fcd86795e56f3fa686746ed9a751f0af126c3066759f931ca891729ea502c",
    },
    "LYFT": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "f63ef1553505969ddcd764e63eee766dc83bbea9f4094e5291325886ea161174",
    },
    "MA": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st5.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 5.0,
        "tier": 3,
        "sha256": "75ba32651937944f51fd60e7a889624c19bf0f8ae1a386d3bdf3328e2db940b1",
    },
    "MANU": {
        "kind": "gate",
        "spec": "gate_sma|n150|d20|b0.0",
        "gate_type": "sma",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "ddf326678c59904f47fc8aeea12cd00676b38176511953e1e8c812e6e9bb73e7",
    },
    "MCHP": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "5c41005a0d8a6575d9e503ba880bcfd96633d28d909cf72484da994cf176edd6",
    },
    "META": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "1a1e19d435badbf8c187e61bd70c3814ee01e2649e23861f1838f7096a717252",
    },
    "MMM": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st3.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 3.0,
        "tier": 3,
        "sha256": "f01c044fb14967afa083f1825366c4ec3aa6a6e32ec25e0c5bb0659efacf7cb4",
    },
    "MP": {
        "kind": "rule",
        "spec": "D1_obv|u0.5|e0.0",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("obv_slope", 1.0), ("ad_slope", 1.0)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "eeb287822dc3daf0962d6bed686a1e11d15cdcb7b5fa2addc0b626447fba453f",
    },
    "MRK": {
        "kind": "rule",
        "spec": "A1_ma_stack|u0.15|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_dist", 1.0), ("sma50_dist", 1.0), ("sma200_dist", 1.0), ("ema20_50", 1.0), ("ema50_200", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "be32aad0b170d5fd20f6880db97ff7b8460faafcea8587944edb4de88e9b4339",
    },
    "MRNA": {
        "kind": "rule",
        "spec": "A3_momentum|u0.35|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("roc20", 1.0), ("roc60", 1.0), ("roc120", 1.0), ("mom_12_1", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "da25ba44ba0a8a6bc8d600dcbc8343130980471050500d909f8d0fb0b67cce3b",
    },
    "MRVL": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "11da245358cbbd91dbf08bd55514e44b88419824c32487ad8a1ad3f37468e52c",
    },
    "MSOS": {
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
        "sha256": "dca0364c1a7d9fca8db4eaf978e8a2b59e5724c01c786a661a56582ad140e921",
    },
    "MSTR": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 2,
        "sha256": "2f38bfe30db8e6d8b32f5664520b91efc10e37461b112f1a9bfb201091ef60bd",
    },
    "MSTU": {
        "kind": "rule",
        "spec": "B3_range_pos|u0.35|e0.0",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dc20_pos", 1.0), ("dc55_pos", 1.0), ("kc_pos", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "7b5c865b96ae176fa4b7ff455cb8b95fc9ce7a04dbf4958ca4e7e135fe1c7bd9",
    },
    "MT": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st8.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 8.0,
        "tier": 3,
        "sha256": "1c623e054b2091e7b8322782656687231e713790fdc51d4da80ba263a95748c9",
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
    "MVIS": {
        "kind": "rule",
        "spec": "B2_vol_regime|u0.35|e0.1",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("hvol_ratio", -0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "0059c4d4d96d400a8bc1b33aaee9a129f91e09f8e5eca117015a8d46e68b6d25",
    },
    "NAK": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.0,
        "tier": 2,
        "sha256": "1fc6f7551f50bedeb8ade3a04c434ad72062e62184f081c211fd93517b66f3a5",
    },
    "NKE": {
        "kind": "rule",
        "spec": "C3_regression|u0.5|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "8dd7b1080022276ae791be09072f066d3dbf55e53ba3bce210c2b7be1c6ac467",
    },
    "NTAP": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 0,
        "band": 0.02,
        "tier": 3,
        "sha256": "e005723350384344ae779ba31e54e511f41837a5174839ee835c139797b1bac8",
    },
    "NUE": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.35|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "65c1c47e0611e8d219b95f667fcc90682577b70033faeb6294fbad08b9d2b396",
    },
    "NVAX": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 0,
        "band": 0.02,
        "tier": 2,
        "sha256": "aac69b3a58d6582a3949e7c46cedd699ff48ad621fa937d04684f2c3fc67cc56",
    },
    "NVTS": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.15|e0.1",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.15,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "35a1a3a4fffa7342fa4ddf41c857f01d524c3b8d537f7c27b36fde136b7813e7",
    },
    "OKTA": {
        "kind": "gate",
        "spec": "gate_sma|n200|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.05,
        "tier": 3,
        "sha256": "5751e0ee3898ca2bb01f06f78e21b5d0b8660b1a119e2faf12e3b6006e4e9639",
    },
    "ON": {
        "kind": "rule",
        "spec": "C3_regression|u0.5|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "4426c5f89413076e8854e918d2888aa6b6a168ff868bb26a40a95b0ad848596a",
    },
    "ORCL": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "96f28449a649c051e4f0717db462bdb655960f424e45bdd81afb95a2affeb98f",
    },
    "OXY": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "94f25002b75b611967375ae5cbf3772177d4dbd2e19ae60320132e3d158e8514",
    },
    "PAA": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d10|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 10,
        "band": 0.0,
        "tier": 3,
        "sha256": "995f8322c97f15ecb644264aadfd8bfccb8380d1ef3149044ba9e9302dc1a499",
    },
    "PAAS": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st3.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 3.0,
        "tier": 3,
        "sha256": "2ca761f08394b4dc67258097ac0b8e912461ae2c735748d6df60267464cfc222",
    },
    "PBR": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d10|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 10,
        "band": 0.0,
        "tier": 3,
        "sha256": "2fdd832da13eeaada195fb82de13857af4470c2d7cd486f9b4e3d0343980132c",
    },
    "PCG": {
        "kind": "rule",
        "spec": "A1_ma_stack|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_dist", 1.0), ("sma50_dist", 1.0), ("sma200_dist", 1.0), ("ema20_50", 1.0), ("ema50_200", 1.0)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "b2199641bd8193dfd20aa51877969762770cb86d2c379c44ee2b29971abcd024",
    },
    "PCT": {
        "kind": "rule",
        "spec": "A1_ma_stack|u0.35|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_dist", 1.0), ("sma50_dist", 1.0), ("sma200_dist", 1.0), ("ema20_50", 1.0), ("ema50_200", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "1867b181c3d4d2be12b2e57416ff7abf34584454eb8e3e3d5c4329ad2d131298",
    },
    "PENN": {
        "kind": "gate",
        "spec": "gate_sma|n50|d0|b0.05",
        "gate_type": "sma",
        "gate_n": 50,
        "dwell": 0,
        "band": 0.05,
        "tier": 3,
        "sha256": "2f5106dfe22d43e441cb2c94e35935784b2b895d8827066ff64840b1f43fcb12",
    },
    "PINS": {
        "kind": "rule",
        "spec": "C2_swing_struct|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("struct_mid", 1.0), ("dist_res", 1.0), ("dist_sup", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "01a9167172818e5db7f3d0f87eb073b4d2b3536e4206e5c3c6232a72659807e9",
    },
    "PLUG": {
        "kind": "rule",
        "spec": "E2_trendsig|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "z",
        "norm_win": 252,
        "terms": [("trend_t", 1.0), ("ret_mean20", 1.0), ("autocorr20", 0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "b9c0884986454e26da6350a511c379cb1f5762533996a108cc430cb9091e392b",
    },
    "PPG": {
        "kind": "rule",
        "spec": "C4_donchian|u0.15|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "ee2f59277cb8d545028f674d5433f29ce604a108aaeb103debd3fa2ea10db943",
    },
    "PSKY": {
        "kind": "gate",
        "spec": "gate_sma|n50|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 50,
        "dwell": 10,
        "band": 0.05,
        "tier": 3,
        "sha256": "a98baef2808050b2a6861cf308115ca575f67f5fd01f0ec19f85989def012319",
    },
    "QCOM": {
        "kind": "rule",
        "spec": "F3_chop|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "d77467800f87ad092f1d60f0257cc1cc394d0d974e3fd2368d93194f6ebd6e81",
    },
    "RBLX": {
        "kind": "rule",
        "spec": "A3_momentum|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("roc20", 1.0), ("roc60", 1.0), ("roc120", 1.0), ("mom_12_1", 1.0)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "526a1ca12acc47a4a5f38362b5532fa051528505e916ac7edf13d35a6e5cf5ee",
    },
    "REGN": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st3.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 3.0,
        "tier": 3,
        "sha256": "5a9f76722c98f0c1f136d9a8f6ca830de6dca4959b07466b708cc9085253d600",
    },
    "RIOT": {
        "kind": "rule",
        "spec": "C3_regression|u0.25|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "b344b6feeebea62c6adff526bdccd34354fd7ad349f3de323bd15ae1c25420ab",
    },
    "SAP": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st5.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 5.0,
        "tier": 3,
        "sha256": "909444e1c61fe73ac741094e93b4d0b6e3ae47d555d60003f1f4d9d59e6fc702",
    },
    "SCHW": {
        "kind": "gate",
        "spec": "gate_sma|n50|d0|b0.05",
        "gate_type": "sma",
        "gate_n": 50,
        "dwell": 0,
        "band": 0.05,
        "tier": 3,
        "sha256": "1bba3f2eb595a8d7b34ce0aa85403be76df861fa1abec6cb3f04998d52dfe3d6",
    },
    "SEDG": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 0,
        "band": 0.02,
        "tier": 2,
        "sha256": "d96e40b65dc7fb4ab1c8bc98a33c1316546e6c71ea09fe45df8284a640585b3e",
    },
    "SHOP": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.02,
        "tier": 3,
        "sha256": "fbb34303bac9874df60c7007a348f146158aced1936a298aaff7f99abc893d72",
    },
    "SMCI": {
        "kind": "rule",
        "spec": "A3_momentum|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("roc20", 1.0), ("roc60", 1.0), ("roc120", 1.0), ("mom_12_1", 1.0)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "aa48918e7535b78885ba3baaf469b11d992b890954829f5837237301394668b4",
    },
    "SNAP": {
        "kind": "rule",
        "spec": "C1_breakout|u0.25|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.25,
        "exit_band": 0.2,
        "tier": 3,
        "sha256": "50f81e705ae8df3437b5a327b8ee69218a15144c40cec81e840b5e46f710c5eb",
    },
    "SNOW": {
        "kind": "rule",
        "spec": "C3_regression|u0.25|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "3faddb274350ba78c78d7571578ea4077665aaf7f1cacce19c9b9e46190e5daa",
    },
    "SNPS": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "1e92ca4dce03e13666dd95dcb3ba4335871ead4753484f924bcf279b8f872308",
    },
    "SOXL": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 2,
        "sha256": "df102d248053a360628b279d508df71bd04dff8ba529a3398817a0ad2349ea38",
    },
    "STLA": {
        "kind": "rule",
        "spec": "D1_obv|u0.35|e0.1",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("obv_slope", 1.0), ("ad_slope", 1.0)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "4c58b6fa47dfe6c55120f49138667cf9a831cb09d7cf769c9f9750327532cccc",
    },
    "STX": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "69710960664ebd8f9549defc8b927dd522f3047142a69fff2bd0bc744dfe5527",
    },
    "TDOC": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st5.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 5.0,
        "tier": 3,
        "sha256": "673dc5005cec64f0185137634628360607c5e5d308bc310a74acb8617b13a518",
    },
    "TEAM": {
        "kind": "rule",
        "spec": "C3_regression|u0.5|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "679e044c5be3437422028e46256526ba62839f63f20431e0c52029c2d81ccfff",
    },
    "TECK": {
        "kind": "rule",
        "spec": "A4_macd_adx|u0.35|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("macd_hist", 1.0), ("macd_hist_slope", 0.5), ("di_diff", 1.0), ("adx14", 0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "f94ab9f2ea1a725b572ad7a0a037f369bc85a2a53ab12876b6c372d2e225183c",
    },
    "TEVA": {
        "kind": "gate",
        "spec": "gate_sma|n200|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.05,
        "tier": 3,
        "sha256": "0966ee26747bb1008b5d77e81791aa2148fc2e87080b70d961d2f8ed7378cb7f",
    },
    "TGT": {
        "kind": "mahyst",
        "spec": "mahyst|f50|s200|b0.03",
        "fast": 50,
        "slow": 200,
        "band": 0.03,
        "tier": 3,
        "sha256": "e5807f9c0bc99dd82e1ec66a8a851fce3069fc89697783d72680ce3b63ecc133",
    },
    "TIGR": {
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
        "sha256": "24f9ba3192d1b1167b1bee83e0d751773439cb406667e81e8d0db472e3b4334b",
    },
    "TJX": {
        "kind": "gate",
        "spec": "gate_sma|n250|d0|b0.0",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 0,
        "band": 0.0,
        "tier": 3,
        "sha256": "f18534631a85188850733cd9729d4b15802e9f7e1340bff6c2a9eb0f0d3a556a",
    },
    "TMO": {
        "kind": "rule",
        "spec": "I1_rs_spy|u0.25|e0.0",
        "family": "context",
        "block": "context",
        "norm": "z",
        "norm_win": 252,
        "terms": [("rs_spy20", 1.0), ("rs_spy60", 1.0), ("mkt_bull", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "79a2e451fefc11c1ab94567724e939c35abab2ef2533f138d272bb49dab5ca02",
    },
    "TQQQ": {
        "kind": "rule",
        "spec": "B2_vol_regime|u0.35|e0.0",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("hvol_ratio", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "69e2eb3d6be10dc74a663f060140ea0ee1922192d4becdec0c7effbbc6a09c10",
    },
    "TTWO": {
        "kind": "rule",
        "spec": "B1_bollinger|u0.35|e0.0",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("bb_pctb", 1.0), ("bb_bw_rank", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "440f40f35e3daf72de6704e418c7d5fb02ddea540a573d2a2c885f98ea715e34",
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
    "TXN": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "b6c1aa98734987f8424f31312da5d5c95d3cba61b1cfca10c83d5ff9f965a2c4",
    },
    "TZA": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.2",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.2,
        "tier": 2,
        "sha256": "d741254c7aad173bcd7b23224f54dc11e81be6f49fe7b7a42bb46468441936ae",
    },
    "UAMY": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st3.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 3.0,
        "tier": 3,
        "sha256": "324c786748f3d701366f33b5453f8922f22e711aad2f96ae080fe2979d46dd63",
    },
    "UPS": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st5.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 5.0,
        "tier": 3,
        "sha256": "f229eff29fbb8c5c5c9d2f2d854672c6e71dc613129f6386d7f68bb19e1e08ef",
    },
    "UWMC": {
        "kind": "rule",
        "spec": "C3_regression|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "z",
        "norm_win": 252,
        "terms": [("reg_slope20", 1.0), ("reg_slope60", 1.0), ("reg_r2_60", 0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "9acd9020283d4eecd5d6979011137e5e2d4809ec5c03957a55e32c2cbd75cb9b",
    },
    "V": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st3.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 3.0,
        "tier": 3,
        "sha256": "e38f03a85b3082e3eb9be8caf532bbe7945aa09d10bd6fabe68938435026389f",
    },
    "VALE": {
        "kind": "rule",
        "spec": "F3_chop|u0.15|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "97546a2f9d44382c03606ca595089dd140d5f7e494f655206e8102e519fd8e46",
    },
    "VERU": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d10|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.02,
        "tier": 2,
        "sha256": "67a99d0604486969e37021cb1e9ad8a1f79757ae85774e29fe00a35ae99712f5",
    },
    "VOD": {
        "kind": "rule",
        "spec": "I3_vix|u0.25|e0.1",
        "family": "context",
        "block": "context",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vix_pct", -1.0), ("vix_roc20", -0.5)],
        "enter": 0.25,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "1dda06442e7ef8760fada5c07b4effdcc770b70915b06fe4334d5b53a5c5f71f",
    },
    "VRT": {
        "kind": "gate",
        "spec": "gate_sma|n100|d10|b0.0",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 10,
        "band": 0.0,
        "tier": 2,
        "sha256": "aa4cc5accade6ad3de41fb13d2fdc00f984b2691fc18aa4b11762c99b54bce23",
    },
    "VZ": {
        "kind": "rule",
        "spec": "D3_volbreak|u0.15|e0.0",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("vol_rel20", 1.0), ("pv_conf", 1.0), ("vwt_mom", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "bd4ecc90e3616d658cc8e200eb0647ac93b6a5c0d86ee8d88f982ccc94db9ff7",
    },
    "WEN": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d0|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 0,
        "band": 0.0,
        "tier": 3,
        "sha256": "2285f5f26e220fc6b78edeebf65d6538aafd9dea7452a77e972a72c5cdff965e",
    },
    "WOOF": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "ed1a1f51330ac1878248ffd168166935d40501fca2e0e8e38168a4b29e7d287c",
    },
    "WWR": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d0|b0.0",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 0,
        "band": 0.0,
        "tier": 2,
        "sha256": "95b091eb19431a927f25913126f965b2158bd93a456ab2db3018c5f57892b35f",
    },
    "XOM": {
        "kind": "rule",
        "spec": "D3_volbreak|u0.15|e0.0",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("vol_rel20", 1.0), ("pv_conf", 1.0), ("vwt_mom", 1.0)],
        "enter": 0.15,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "8f2f0aa68683d2d44c34db1c599a92943bc26d845bb128c8083fbc97baa22be8",
    },
    "XP": {
        "kind": "rule",
        "spec": "D1_obv|u0.5|e0.0",
        "family": "volume",
        "block": "volume",
        "norm": "z",
        "norm_win": 252,
        "terms": [("obv_slope", 1.0), ("ad_slope", 1.0)],
        "enter": 0.5,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "33c926d69ede30ee40df839a4e48a833a4baea9c02387bdb9f5e9e3296605b69",
    },
}

NAMES = {
        "AAL": "AAL",
        "AAOI": "AAOI",
        "ABAT": "ABAT",
        "ABR": "ABR",
        "ABT": "ABT",
        "ADI": "ADI",
        "ADP": "ADP",
        "AEM": "AEM",
        "AFRM": "AFRM",
        "AG": "AG",
        "ALB": "ALB",
        "ALT": "ALT",
        "AMBA": "AMBA",
        "AMC": "AMC",
        "AMD": "AMD",
        "AMGN": "AMGN",
        "AMZN": "AMZN",
        "ANF": "ANF",
        "ANVS": "ANVS",
        "APLD": "APLD",
        "APP": "APP",
        "AR": "AR",
        "ASO": "ASO",
        "ASST": "ASST",
        "ASTS": "ASTS",
        "AUR": "AUR",
        "AVAV": "AVAV",
        "BAX": "BAX",
        "BB": "BB",
        "BBWI": "BBWI",
        "BHC": "BHC",
        "BIIB": "BIIB",
        "BILI": "BILI",
        "BILL": "BILL",
        "BMY": "BMY",
        "BSX": "BSX",
        "BTU": "BTU",
        "BUD": "BUD",
        "BURL": "BURL",
        "CAH": "CAH",
        "CAR": "CAR",
        "CAT": "CAT",
        "CC": "CC",
        "CDNS": "CDNS",
        "CELH": "CELH",
        "CF": "CF",
        "CHTR": "CHTR",
        "CHWY": "CHWY",
        "CIEN": "CIEN",
        "CL": "CL",
        "CLOV": "CLOV",
        "CLSK": "CLSK",
        "CMG": "CMG",
        "CNC": "CNC",
        "COF": "COF",
        "CONL": "CONL",
        "CPB": "CPB",
        "CRM": "CRM",
        "CSCO": "CSCO",
        "CSIQ": "CSIQ",
        "CVS": "CVS",
        "CZR": "CZR",
        "DDD": "DDD",
        "DELL": "DELL",
        "DKNG": "DKNG",
        "DKS": "DKS",
        "DNN": "DNN",
        "DOCU": "DOCU",
        "DOW": "DOW",
        "DVN": "DVN",
        "EH": "EH",
        "EMR": "EMR",
        "ENPH": "ENPH",
        "EOG": "EOG",
        "EOSE": "EOSE",
        "ETSY": "ETSY",
        "FCEL": "FCEL",
        "FCX": "FCX",
        "FISV": "FISV",
        "FOXA": "FOXA",
        "FSLY": "FSLY",
        "GE": "GE",
        "GEO": "GEO",
        "GLW": "GLW",
        "GME": "GME",
        "GNRC": "GNRC",
        "GSK": "GSK",
        "HLF": "HLF",
        "HOG": "HOG",
        "HOOD": "HOOD",
        "HPE": "HPE",
        "HPQ": "HPQ",
        "HTZ": "HTZ",
        "HUT": "HUT",
        "HWM": "HWM",
        "IBM": "IBM",
        "INO": "INO",
        "INTC": "INTC",
        "IOVA": "IOVA",
        "IP": "IP",
        "JMIA": "JMIA",
        "KOPN": "KOPN",
        "KR": "KR",
        "KTOS": "KTOS",
        "LAC": "LAC",
        "LCID": "LCID",
        "LEVI": "LEVI",
        "LHX": "LHX",
        "LI": "LI",
        "LITE": "LITE",
        "LLY": "LLY",
        "LMND": "LMND",
        "LMT": "LMT",
        "LNG": "LNG",
        "LQDA": "LQDA",
        "LRCX": "LRCX",
        "LUMN": "LUMN",
        "LVS": "LVS",
        "LYFT": "LYFT",
        "MA": "MA",
        "MANU": "MANU",
        "MCHP": "MCHP",
        "META": "META",
        "MMM": "MMM",
        "MP": "MP",
        "MRK": "MRK",
        "MRNA": "MRNA",
        "MRVL": "MRVL",
        "MSOS": "MSOS",
        "MSTR": "MSTR",
        "MSTU": "MSTU",
        "MT": "MT",
        "MU": "MU",
        "MVIS": "MVIS",
        "NAK": "NAK",
        "NKE": "NKE",
        "NTAP": "NTAP",
        "NUE": "NUE",
        "NVAX": "NVAX",
        "NVTS": "NVTS",
        "OKTA": "OKTA",
        "ON": "ON",
        "ORCL": "ORCL",
        "OXY": "OXY",
        "PAA": "PAA",
        "PAAS": "PAAS",
        "PBR": "PBR",
        "PCG": "PCG",
        "PCT": "PCT",
        "PENN": "PENN",
        "PINS": "PINS",
        "PLUG": "PLUG",
        "PPG": "PPG",
        "PSKY": "PSKY",
        "QCOM": "QCOM",
        "RBLX": "RBLX",
        "REGN": "REGN",
        "RIOT": "RIOT",
        "SAP": "SAP",
        "SCHW": "SCHW",
        "SEDG": "SEDG",
        "SHOP": "SHOP",
        "SMCI": "SMCI",
        "SNAP": "SNAP",
        "SNOW": "SNOW",
        "SNPS": "SNPS",
        "SOXL": "SOXL",
        "STLA": "STLA",
        "STX": "STX",
        "TDOC": "TDOC",
        "TEAM": "TEAM",
        "TECK": "TECK",
        "TEVA": "TEVA",
        "TGT": "TGT",
        "TIGR": "TIGR",
        "TJX": "TJX",
        "TMO": "TMO",
        "TQQQ": "TQQQ",
        "TTWO": "TTWO",
        "TWLO": "TWLO",
        "TXN": "TXN",
        "TZA": "TZA",
        "UAMY": "UAMY",
        "UPS": "UPS",
        "UWMC": "UWMC",
        "V": "V",
        "VALE": "VALE",
        "VERU": "VERU",
        "VOD": "VOD",
        "VRT": "VRT",
        "VZ": "VZ",
        "WEN": "WEN",
        "WOOF": "WOOF",
        "WWR": "WWR",
        "XOM": "XOM",
        "XP": "XP"
    }

SYMBOLS = sorted(FROZEN.keys())


# ---------------------------------------------------------------------------
# causal feature library (features.py, verbatim)
# ---------------------------------------------------------------------------
EPS = 1e-12


# ---------------------------------------------------------------------------
# 1. TREND AND MOMENTUM
# ---------------------------------------------------------------------------
def _ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def _wma(s: pd.Series, n: int) -> pd.Series:
    w = np.arange(1, n + 1, dtype=float)
    w /= w.sum()
    return s.rolling(n, min_periods=n).apply(lambda x: float(np.dot(x, w)), raw=True)


def _rma(s: pd.Series, n: int) -> pd.Series:      # Wilder smoothing
    return s.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = _rma(d.clip(lower=0.0), n)
    dn = _rma((-d).clip(lower=0.0), n)
    rs = up / (dn + EPS)
    return 100.0 - 100.0 / (1.0 + rs)


def macd(close: pd.Series, fast=12, slow=26, sig=9):
    line = _ema(close, fast) - _ema(close, slow)
    signal = _ema(line, sig)
    return line, signal, line - signal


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


def stochastic(df: pd.DataFrame, n: int = 14, d: int = 3):
    hh = df["high"].rolling(n, min_periods=n).max()
    ll = df["low"].rolling(n, min_periods=n).min()
    k = 100.0 * (df["close"] - ll) / (hh - ll + EPS)
    return k, k.rolling(d, min_periods=d).mean()


def williams_r(df: pd.DataFrame, n: int = 14) -> pd.Series:
    hh = df["high"].rolling(n, min_periods=n).max()
    ll = df["low"].rolling(n, min_periods=n).min()
    return -100.0 * (hh - df["close"]) / (hh - ll + EPS)


def cci(df: pd.DataFrame, n: int = 20) -> pd.Series:
    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    ma = tp.rolling(n, min_periods=n).mean()
    md = tp.rolling(n, min_periods=n).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True)
    return (tp - ma) / (0.015 * md + EPS)


def aroon(df: pd.DataFrame, n: int = 25):
    hi = df["high"].rolling(n + 1, min_periods=n + 1).apply(np.argmax, raw=True)
    lo = df["low"].rolling(n + 1, min_periods=n + 1).apply(np.argmin, raw=True)
    up = 100.0 * hi / n
    dn = 100.0 * lo / n
    return up - dn, up, dn


def slope(s: pd.Series, n: int) -> pd.Series:
    """Causal least-squares slope over the trailing n bars, normalised by price."""
    x = np.arange(n, dtype=float)
    x -= x.mean()
    denom = float(np.dot(x, x))

    def _f(y):
        return float(np.dot(y, x)) / denom

    return s.rolling(n, min_periods=n).apply(_f, raw=True) / (s.abs() + EPS)


def trend_features(df: pd.DataFrame) -> pd.DataFrame:
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    for n in (5, 10, 20, 50, 100, 200):
        f[f"sma{n}_dist"] = c / c.rolling(n, min_periods=n).mean() - 1.0
        f[f"ema{n}_dist"] = c / _ema(c, n) - 1.0
    for n in (10, 20):
        f[f"wma{n}_dist"] = c / _wma(c, n) - 1.0
    f["ema20_50"] = _ema(c, 20) / _ema(c, 50) - 1.0
    f["ema50_200"] = _ema(c, 50) / _ema(c, 200) - 1.0
    f["sma20_50"] = c.rolling(20, min_periods=20).mean() / c.rolling(50, min_periods=50).mean() - 1.0
    f["sma50_200"] = c.rolling(50, min_periods=50).mean() / c.rolling(200, min_periods=200).mean() - 1.0

    f["sma20_slope"] = slope(c.rolling(20, min_periods=20).mean(), 10)
    f["sma50_slope"] = slope(c.rolling(50, min_periods=50).mean(), 20)
    f["sma200_slope"] = slope(c.rolling(200, min_periods=200).mean(), 40)
    f["ema20_slope"] = slope(_ema(c, 20), 10)
    f["sma50_accel"] = f["sma50_slope"].diff(10)
    f["sma20_accel"] = f["sma20_slope"].diff(5)

    for n in (5, 10, 20, 60, 120, 250):
        f[f"roc{n}"] = c.pct_change(n)

    f["mom_12_1"] = c.shift(21) / c.shift(252) - 1.0
    f["mom_6_1"] = c.shift(21) / c.shift(126) - 1.0

    f["rsi14"] = rsi(c, 14)
    f["rsi30"] = rsi(c, 30)
    f["rsi14_slope"] = f["rsi14"].diff(5)
    ml, ms, mh = macd(c)
    f["macd_hist"] = mh / (c + EPS)
    f["macd_line"] = ml / (c + EPS)
    f["macd_hist_slope"] = mh.diff(5) / (c + EPS)
    a, pdi, mdi = adx_dmi(df, 14)
    f["adx14"] = a
    f["di_diff"] = (pdi - mdi) / 100.0
    f["adx_slope"] = a.diff(10)
    k, d = stochastic(df, 14, 3)
    f["stoch_k"] = k
    f["stoch_kd"] = k - d
    f["willr14"] = williams_r(df, 14)
    f["cci20"] = cci(df, 20)
    ar, aup, adn = aroon(df, 25)
    f["aroon_osc"] = ar
    f["aroon_up"] = aup
    f["aroon_dn"] = adn
    f["trend_persist"] = (np.sign(c.diff()).rolling(20, min_periods=20).mean())
    f["up_days_20"] = (c.diff() > 0).rolling(20, min_periods=20).mean()
    return f


# ---------------------------------------------------------------------------
# 2. VOLATILITY AND RANGE
# ---------------------------------------------------------------------------
def bb(close: pd.Series, n: int = 20, k: float = 2.0):
    ma = close.rolling(n, min_periods=n).mean()
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    up, lo = ma + k * sd, ma - k * sd
    pctb = (close - lo) / (up - lo + EPS)
    bw = (up - lo) / (ma + EPS)
    return up, lo, ma, pctb, bw


def keltner(df: pd.DataFrame, n: int = 20, k: float = 2.0):
    ma = _ema(df["close"], n)
    a = atr(df, n)
    return ma + k * a, ma - k * a


def donchian(df: pd.DataFrame, n: int = 20):
    return (df["high"].rolling(n, min_periods=n).max(),
            df["low"].rolling(n, min_periods=n).min())


def volatility_features(df: pd.DataFrame) -> pd.DataFrame:
    c, h, l = df["close"], df["high"], df["low"]
    f = pd.DataFrame(index=df.index)
    a14 = atr(df, 14)
    f["atr14_norm"] = a14 / (c + EPS)
    f["atr_norm_slope"] = f["atr14_norm"].pct_change(10)
    f["atr_ratio"] = a14 / (atr(df, 50) + EPS)
    r = np.log(c / c.shift(1))
    for n in (10, 20, 60):
        f[f"hvol{n}"] = r.rolling(n, min_periods=n).std(ddof=0) * np.sqrt(252)
    f["hvol_ratio"] = f["hvol10"] / (f["hvol60"] + EPS)
    up, lo, ma, pctb, bw = bb(c, 20, 2.0)
    f["bb_pctb"] = pctb
    f["bb_bw"] = bw
    f["bb_bw_rank"] = bw.rolling(252, min_periods=60).rank(pct=True)
    f["bb_bw_slope"] = bw.pct_change(10)
    f["bb_bw_squeeze"] = (bw <= bw.rolling(60, min_periods=60).quantile(0.20)).astype(float)
    ku, kl = keltner(df, 20, 2.0)
    f["kc_pos"] = (c - kl) / (ku - kl + EPS)
    du, dl = donchian(df, 20)
    f["dc20_pos"] = (c - dl) / (du - dl + EPS)
    du55, dl55 = donchian(df, 55)
    f["dc55_pos"] = (c - dl55) / (du55 - dl55 + EPS)
    f["range20_norm"] = (h.rolling(20, min_periods=20).max() -
                         l.rolling(20, min_periods=20).min()) / (c + EPS)
    f["range_expansion"] = (f["range20_norm"] /
                            (f["range20_norm"].rolling(60, min_periods=60).mean() + EPS))
    f["gap"] = (df["open"] - c.shift(1)) / (c.shift(1) + EPS)
    f["gap_abs"] = f["gap"].abs()
    f["vov"] = r.rolling(20, min_periods=20).std(ddof=0).rolling(20, min_periods=20).std(ddof=0)
    return f


# ---------------------------------------------------------------------------
# 3. PRICE STRUCTURE (all pivots confirmed causally)
# ---------------------------------------------------------------------------
def confirmed_pivots(high: np.ndarray, low: np.ndarray, w: int):
    """
    Returns arrays ph[i], pl[i] = the most recent CONFIRMED pivot high/low price
    known AT bar i. A pivot high at bar j needs w bars on both sides, so it only
    becomes known at bar j+w. This is strictly causal.
    """
    n = len(high)
    ph = np.full(n, np.nan)
    pl = np.full(n, np.nan)
    last_ph = np.nan
    last_pl = np.nan
    # precompute pivot flags
    is_ph = np.zeros(n, dtype=bool)
    is_pl = np.zeros(n, dtype=bool)
    for j in range(w, n - w):
        seg_h = high[j - w:j + w + 1]
        seg_l = low[j - w:j + w + 1]
        if high[j] == seg_h.max() and (seg_h < high[j]).sum() >= w:
            is_ph[j] = True
        if low[j] == seg_l.min() and (seg_l > low[j]).sum() >= w:
            is_pl[j] = True
    for i in range(n):
        k = i - w                      # pivot at k is confirmed at i
        if k >= 0:
            if is_ph[k]:
                last_ph = high[k]
            if is_pl[k]:
                last_pl = low[k]
        ph[i] = last_ph
        pl[i] = last_pl
    return ph, pl


def structure_features(df: pd.DataFrame, w: int = 5) -> pd.DataFrame:
    c, h, l = df["close"].to_numpy(float), df["high"].to_numpy(float), df["low"].to_numpy(float)
    f = pd.DataFrame(index=df.index)
    ph, pl = confirmed_pivots(h, l, w)
    f["dist_res"] = c / (ph + EPS) - 1.0          # >=0 means above prior confirmed pivot high
    f["dist_sup"] = c / (pl + EPS) - 1.0
    f["above_res"] = np.where(np.isnan(ph), np.nan, (c > ph).astype(float))
    f["below_sup"] = np.where(np.isnan(pl), np.nan, (c < pl).astype(float))
    f["struct_mid"] = np.where(np.isnan(ph) | np.isnan(pl), np.nan,
                               (c - pl) / (ph - pl + EPS))

    def roll_ext(s, ww, fn):
        return s.rolling(ww, min_periods=ww).apply(fn, raw=True)

    hh20 = h
    f["hh20"] = pd.Series(h, index=df.index).rolling(20, min_periods=20).max()
    f["ll20"] = pd.Series(l, index=df.index).rolling(20, min_periods=20).min()
    f["hh55"] = pd.Series(h, index=df.index).rolling(55, min_periods=55).max()
    f["ll55"] = pd.Series(l, index=df.index).rolling(55, min_periods=55).min()
    ch = pd.Series(c, index=df.index)
    f["dist_hh20"] = ch / (f["hh20"] + EPS) - 1.0
    f["dist_ll20"] = ch / (f["ll20"] + EPS) - 1.0
    f["dist_hh55"] = ch / (f["hh55"] + EPS) - 1.0
    f["dist_ll55"] = ch / (f["ll55"] + EPS) - 1.0
    f["new_hi20"] = (ch >= f["hh20"]).astype(float)
    f["new_lo20"] = (ch <= f["ll20"]).astype(float)
    f["bars_since_hh20"] = _bars_since(ch, f["hh20"])
    f["bars_since_ll20"] = _bars_since(ch, f["ll20"])
    # higher-high / higher-low structure counts over trailing windows
    f["hh_count20"] = ((f["hh20"].diff() > 0).rolling(20, min_periods=20).mean())
    f["ll_count20"] = ((f["ll20"].diff() < 0).rolling(20, min_periods=20).mean())
    # rolling regression slope of price (structural trend)
    f["reg_slope20"] = slope(ch, 20)
    f["reg_slope60"] = slope(ch, 60)
    f["reg_r2_60"] = rolling_r2(ch, 60)
    return f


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


def rolling_r2(s: pd.Series, n: int) -> pd.Series:
    x = np.arange(n, dtype=float)
    xc = x - x.mean()
    sxx = float(np.dot(xc, xc))
    y = s.to_numpy(float)
    out = np.full(len(y), np.nan)
    for i in range(n - 1, len(y)):
        seg = y[i - n + 1:i + 1]
        yc = seg - seg.mean()
        syy = float(np.dot(yc, yc))
        if syy <= EPS:
            out[i] = 0.0
            continue
        b = float(np.dot(xc, yc)) / sxx
        a = seg.mean() - b * x.mean()
        pred = a + b * x
        ssr = float(np.dot(seg - pred, seg - pred))
        out[i] = 1.0 - ssr / syy
    return pd.Series(out, index=s.index)


# ---------------------------------------------------------------------------
# 4. VOLUME
# ---------------------------------------------------------------------------
def volume_features(df: pd.DataFrame) -> pd.DataFrame:
    c, v = df["close"], df["volume"].astype(float)
    f = pd.DataFrame(index=df.index)
    f["vol_rel20"] = v / (v.rolling(20, min_periods=20).mean() + EPS)
    f["vol_rel50"] = v / (v.rolling(50, min_periods=50).mean() + EPS)
    f["vol_z60"] = ((v - v.rolling(60, min_periods=60).mean()) /
                    (v.rolling(60, min_periods=60).std(ddof=0) + EPS))
    f["vol_slope"] = slope(v.rolling(20, min_periods=20).mean(), 10)
    f["vol_accel"] = f["vol_rel20"].diff(5)
    f["vol_breakout"] = (v >= v.rolling(60, min_periods=60).quantile(0.90)).astype(float)
    sign = np.sign(c.diff()).fillna(0.0)
    f["obv_slope"] = slope((sign * v).cumsum(), 20)
    f["ad_slope"] = slope(((2 * c - df["high"] - df["low"]) /
                           (df["high"] - df["low"] + EPS) * v).cumsum(), 20)
    mfm = ((c - df["low"]) - (df["high"] - c)) / (df["high"] - df["low"] + EPS)
    f["cmf20"] = (mfm * v).rolling(20, min_periods=20).sum() / (v.rolling(20, min_periods=20).sum() + EPS)
    tp = (df["high"] + df["low"] + c) / 3.0
    mf = tp * v
    pos = mf.where(tp.diff() > 0, 0.0).rolling(14, min_periods=14).sum()
    neg = mf.where(tp.diff() < 0, 0.0).rolling(14, min_periods=14).sum()
    f["mfi14"] = 100.0 - 100.0 / (1.0 + pos / (neg + EPS))
    f["pv_conf"] = np.sign(c.pct_change(10)) * np.sign(f["obv_slope"])
    f["vwt_mom"] = (c.pct_change(20) * f["vol_rel20"])
    return f


# ---------------------------------------------------------------------------
# 5. STATISTICAL TIME-SERIES
# ---------------------------------------------------------------------------
def statistical_features(df: pd.DataFrame) -> pd.DataFrame:
    c = df["close"]
    r = np.log(c / c.shift(1))
    f = pd.DataFrame(index=df.index)
    for n in (20, 60):
        f[f"z_{n}"] = (c - c.rolling(n, min_periods=n).mean()) / \
                      (c.rolling(n, min_periods=n).std(ddof=0) + EPS)
    f["ret_mean20"] = r.rolling(20, min_periods=20).mean() * 252
    f["ret_skew60"] = r.rolling(60, min_periods=60).skew()
    f["ret_kurt60"] = r.rolling(60, min_periods=60).kurt()
    f["autocorr20"] = rolling_autocorr(r, 20)
    f["autocorr60"] = rolling_autocorr(r, 60)
    f["ret_sum5"] = c.pct_change(5)
    f["ret_sum10"] = c.pct_change(10)
    f["ret_sum21"] = c.pct_change(21)
    run_max = c.rolling(252, min_periods=60).max()
    f["dd_252"] = c / (run_max + EPS) - 1.0
    f["time_since_hi"] = _bars_since(c, run_max)
    run_min = c.rolling(252, min_periods=60).min()
    f["du_252"] = c / (run_min + EPS) - 1.0
    f["time_since_lo"] = _bars_since(c.rolling(252, min_periods=60).min().where(
        c <= c.rolling(252, min_periods=60).min() + EPS, np.nan).ffill().fillna(c), run_min) \
        if False else _bars_since_trough(c, run_min)
    f["trend_t"] = slope(c, 60) / (r.rolling(60, min_periods=60).std(ddof=0) + EPS)
    return f


def _bars_since_trough(close: pd.Series, trough: pd.Series) -> pd.Series:
    out = np.full(len(close), np.nan)
    cnt = np.nan
    cv, tv = close.to_numpy(float), trough.to_numpy(float)
    for i in range(len(cv)):
        if np.isnan(tv[i]):
            continue
        if cv[i] <= tv[i] + EPS:
            cnt = 0
        elif not np.isnan(cnt):
            cnt += 1
        out[i] = cnt
    return pd.Series(out, index=close.index)


def rolling_autocorr(r: pd.Series, n: int) -> pd.Series:
    y = r.to_numpy(float)
    out = np.full(len(y), np.nan)
    for i in range(n, len(y)):
        seg = y[i - n + 1:i + 1]
        if np.isnan(seg).any():
            continue
        a, b = seg[:-1], seg[1:]
        sa, sb = a.std(), b.std()
        if sa <= EPS or sb <= EPS:
            out[i] = 0.0
            continue
        out[i] = float(np.corrcoef(a, b)[0, 1])
    return pd.Series(out, index=r.index)


# ---------------------------------------------------------------------------
# 6. REGIME
# ---------------------------------------------------------------------------
def regime_features(df: pd.DataFrame) -> pd.DataFrame:
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    a = atr(df, 14) / (c + EPS)
    q = a.rolling(252, min_periods=120).rank(pct=True)
    f["vol_regime"] = q                                     # 0..1, causal percentile
    f["vol_regime_state"] = np.where(q > 0.66, 2, np.where(q < 0.33, 0, 1)).astype(float)
    ad, _, _ = adx_dmi(df, 14)
    f["adx_regime"] = np.where(ad > 25, 1.0, 0.0)            # trending vs chop
    f["adx_pct"] = ad.rolling(252, min_periods=120).rank(pct=True)
    s50 = slope(c.rolling(50, min_periods=50).mean(), 20)
    f["trend_regime"] = np.where(s50 > 0, 1.0, -1.0)
    f["eff_ratio"] = efficiency_ratio(c, 20)
    f["eff_ratio60"] = efficiency_ratio(c, 60)
    f["chop20"] = 100.0 * np.log10(
        (atr(df, 1).rolling(20, min_periods=20).sum() + EPS) /
        ((df["high"].rolling(20, min_periods=20).max() -
          df["low"].rolling(20, min_periods=20).min()) + EPS)) / np.log10(20)
    return f


def efficiency_ratio(c: pd.Series, n: int) -> pd.Series:
    net = (c - c.shift(n)).abs()
    path = c.diff().abs().rolling(n, min_periods=n).sum()
    return net / (path + EPS)


# ---------------------------------------------------------------------------
# structural state machines (gate.py / models.py, verbatim)
# ---------------------------------------------------------------------------
def gate_dwell_state(df: pd.DataFrame, gate_n: int = 200, dwell: int = 20,
                     band: float = 0.0, gate_type: str = "sma",
                     confirm_extreme: int = 0) -> np.ndarray:
    """
    gate_type: 'sma'  -> close vs SMA(gate_n)
               'slope'-> sign of SMA(gate_n) slope over `confirm_extreme` bars
               'ratio'-> SMA(fast)/SMA(slow) sign, using gate_n as slow, fast=gate_n//4
    dwell    : consecutive bars the opposite condition must persist before flipping.
    confirm_extreme : if >0, an additional requirement that price has made a new
                      confirm_extreme-bar high (bull) / low (bear) before entering.
    """
    c = df["close"].to_numpy(float)
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    n = len(c)

    if gate_type == "sma":
        g = pd.Series(c).rolling(gate_n, min_periods=gate_n).mean().to_numpy()
        want = np.where(c > g + band * g, 1, np.where(c < g - band * g, -1, 0)).astype(np.int8)
    elif gate_type == "slope":
        g = pd.Series(c).rolling(gate_n, min_periods=gate_n).mean()
        s = g.diff(max(1, confirm_extreme))
        want = np.where(s > 0, 1, np.where(s < 0, -1, 0)).astype(np.int8)
    elif gate_type == "ratio":
        f = pd.Series(c).rolling(max(2, gate_n // 4), min_periods=max(2, gate_n // 4)).mean()
        s = pd.Series(c).rolling(gate_n, min_periods=gate_n).mean()
        d = (f / (s + EPS) - 1.0).to_numpy()
        want = np.where(d > band, 1, np.where(d < -band, -1, 0)).astype(np.int8)
    else:
        raise ValueError(gate_type)

    hh = pd.Series(h).rolling(confirm_extreme, min_periods=confirm_extreme).max().to_numpy() \
        if confirm_extreme > 0 else None
    ll = pd.Series(l).rolling(confirm_extreme, min_periods=confirm_extreme).min().to_numpy() \
        if confirm_extreme > 0 else None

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
                if confirm_extreme > 0 and np.isfinite(hh[i]):
                    ok = (c[i] >= hh[i]) if run_sign == 1 else (c[i] <= ll[i])
                    if not ok:
                        st[i] = cur
                        continue
                cur = int(run_sign)
        else:
            if run_sign == -cur and run_len >= dwell:
                if confirm_extreme > 0 and np.isfinite(hh[i]):
                    ok = (c[i] >= hh[i]) if run_sign == 1 else (c[i] <= ll[i])
                    if not ok:
                        st[i] = cur
                        continue
                cur = int(run_sign)
        st[i] = cur
    return st


def donchian_atr_state(df: pd.DataFrame, entry_n: int = 55, exit_atr: float = 3.0,
                       atr_n: int = 20, entry_atr: float = 0.0,
                       trail_atr: float | None = None) -> np.ndarray:
    """
    Classic turtle-style trend following:
      enter LONG  when close makes a new entry_n-day high
      enter SHORT when close makes a new entry_n-day low
      exit on a trailing ATR stop of exit_atr * ATR (or trail_atr if given)
    Optionally require a minimum distance from the band (entry_atr * ATR).
    """
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)
    tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
    atr = pd.Series(np.concatenate([[np.nan], tr])).ewm(alpha=1 / atr_n, adjust=False).mean().to_numpy()
    n = len(c)
    hh = pd.Series(h).rolling(entry_n, min_periods=entry_n).max().to_numpy()
    ll = pd.Series(l).rolling(entry_n, min_periods=entry_n).min().to_numpy()
    st = np.zeros(n, dtype=np.int8)
    cur, anchor = 0, np.nan
    ta = trail_atr if trail_atr is not None else exit_atr
    for i in range(n):
        if not np.isfinite(atr[i]) or not np.isfinite(hh[i]):
            st[i] = cur
            continue
        req = entry_atr * atr[i]
        if cur == 0:
            if c[i] >= hh[i] + req:
                cur, anchor = 1, c[i]
            elif c[i] <= ll[i] - req:
                cur, anchor = -1, c[i]
        elif cur == 1:
            anchor = max(anchor, c[i])
            if c[i] <= anchor - ta * atr[i]:
                cur = 0
        else:
            anchor = min(anchor, c[i])
            if c[i] >= anchor + ta * atr[i]:
                cur = 0
        st[i] = cur
    return st


def ma_trend_state(df: pd.DataFrame, fast: int = 20, slow: int = 100,
                   stop_atr: float = 4.0, atr_n: int = 20,
                   confirm: int = 0) -> np.ndarray:
    """
    Slow MA regime trend follower with an ATR catastrophe stop.
    Long while fast EMA > slow EMA, short while below; exit to neutral only on an
    ATR stop (so it holds the full trend), re-enter on a fresh cross.
    """
    c = df["close"].to_numpy(float)
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    fe = pd.Series(c).ewm(span=fast, adjust=False).mean().to_numpy()
    se = pd.Series(c).ewm(span=slow, adjust=False).mean().to_numpy()
    tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
    atr = pd.Series(np.concatenate([[np.nan], tr])).ewm(alpha=1 / atr_n, adjust=False).mean().to_numpy()
    n = len(c)
    st = np.zeros(n, dtype=np.int8)
    cur, anchor = 0, np.nan
    for i in range(n):
        if not np.isfinite(atr[i]) or not np.isfinite(se[i]):
            st[i] = cur
            continue
        want = 1 if fe[i] > se[i] else -1
        if cur == 0:
            cur, anchor = want, c[i]
        elif cur == 1:
            anchor = max(anchor, c[i])
            if c[i] <= anchor - stop_atr * atr[i]:
                cur = 0
        else:
            anchor = min(anchor, c[i])
            if c[i] >= anchor + stop_atr * atr[i]:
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
# scoring (tournament.py, verbatim)
# ---------------------------------------------------------------------------
def state_from_score(score: np.ndarray, enter_up: float, enter_dn: float,
                     exit_band: float = 0.0) -> np.ndarray:
    """
    Hysteresis state machine on a continuous score:
      go BULLISH when score >= enter_up ; go BEARISH when score <= -enter_dn
      drop to NEUTRAL when |score| <= exit_band.
    """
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


def rule_score(X: pd.DataFrame, spec: dict) -> np.ndarray:
    """
    spec = {"terms": [(col, weight), ...], "norm": "z"|"rank"|"raw"}
    Score is the weighted sum of causally-normalised terms.
    """
    cols = [c for c, _ in spec["terms"]]
    Z = normalize_block(X[cols], spec.get("norm", "z"), spec.get("norm_win", 252))
    s = np.zeros(len(X))
    for c, w in spec["terms"]:
        s = s + w * Z[c].to_numpy(float)
    denom = sum(abs(w) for _, w in spec["terms"])
    return s / (denom + EPS)


def normalize_block(B: pd.DataFrame, mode: str = "z", win: int = 252) -> pd.DataFrame:
    if mode == "z":
        m = B.rolling(win, min_periods=max(30, win // 4)).mean()
        s = B.rolling(win, min_periods=max(30, win // 4)).std(ddof=0)
        return (B - m) / (s + EPS)
    if mode == "rank":
        return B.rolling(win, min_periods=max(30, win // 4)).rank(pct=True) - 0.5
    return B


# ---------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------
BLOCKS = {
    "trend": trend_features,
    "structure": structure_features,
    "statistical": statistical_features,
    "regime": regime_features,
    "volatility": volatility_features,
    "volume": volume_features,
}


CONTEXT_COLS = ["spy_roc20", "spy_roc60", "spy_sma50_dist", "spy_sma200_dist",
                "qqq_sma50_dist", "vix", "vix_roc20", "vix_pct", "rs_spy20",
                "rs_spy60", "rs_qqq20", "rs_iwm20", "mkt_bull"]


def context_features(df: pd.DataFrame, mkt: pd.DataFrame) -> pd.DataFrame:
    """Relative-strength and broad-market features (features.build_context).

    `mkt` is one row per trading date of this market's broad index, with the
    columns spy / qqq / iwm / vix. The names are the research ones; for the
    A-share book they hold SH000300 / SZ399006 / SH000852 / CNVIX, because a US
    close on date D is hours after the Shanghai close on date D and would leak
    the future into every A-share feature.

    Alignment is a left merge onto the target's own dates followed by ffill, so
    the last known index value is used when an index did not trade that day -
    the same rule the research harness applies.
    """
    d = df[["date"]].merge(mkt, on="date", how="left").ffill()
    g = pd.DataFrame(index=df.index)
    g["spy_roc20"] = d["spy"].pct_change(20)
    g["spy_roc60"] = d["spy"].pct_change(60)
    g["spy_sma50_dist"] = d["spy"] / d["spy"].rolling(50, min_periods=50).mean() - 1.0
    g["spy_sma200_dist"] = d["spy"] / d["spy"].rolling(200, min_periods=200).mean() - 1.0
    g["qqq_sma50_dist"] = d["qqq"] / d["qqq"].rolling(50, min_periods=50).mean() - 1.0
    g["vix"] = d["vix"]
    g["vix_roc20"] = d["vix"].pct_change(20)
    g["vix_pct"] = d["vix"].rolling(252, min_periods=120).rank(pct=True)
    g["rs_spy20"] = df["close"].pct_change(20) - d["spy"].pct_change(20)
    g["rs_spy60"] = df["close"].pct_change(60) - d["spy"].pct_change(60)
    g["rs_qqq20"] = df["close"].pct_change(20) - d["qqq"].pct_change(20)
    g["rs_iwm20"] = df["close"].pct_change(20) - d["iwm"].pct_change(20)
    g["mkt_bull"] = (d["spy"] > d["spy"].rolling(50, min_periods=50).mean()).astype(float)
    return g


def build_all(df: pd.DataFrame, mkt: pd.DataFrame | None = None) -> pd.DataFrame:
    """Every causal block, in the research order.

    A frozen config may score terms that live outside the block named by its
    family (B2_vol_regime scores the regime `vol_regime` column), so the whole
    library is assembled and the config selects from it - exactly what
    features.build_all does on the research side.

    `mkt` is only needed by the handful of configs that score context terms; it
    is passed in rather than fetched here so the feature code stays pure.
    """
    X = pd.concat([trend_features(df), volatility_features(df),
                   structure_features(df), volume_features(df),
                   statistical_features(df), regime_features(df)], axis=1)
    if mkt is not None:
        X = pd.concat([X, context_features(df, mkt)], axis=1)
    return X


def build_state(df: pd.DataFrame, sym: str,
                mkt: pd.DataFrame | None = None) -> np.ndarray:
    """Return the full causal state path for a symbol using its frozen config."""
    cfg = FROZEN[sym]
    kind = cfg["kind"]
    if kind == "gate":
        return gate_dwell_state(df, gate_n=cfg["gate_n"], dwell=cfg["dwell"],
                                band=cfg["band"], gate_type=cfg["gate_type"])
    if kind == "donch":
        return donchian_atr_state(df, entry_n=cfg["entry_n"],
                                  exit_atr=cfg["atr_mult"],
                                  trail_atr=cfg["atr_mult"])
    if kind == "matrend":
        return ma_trend_state(df, fast=cfg["fast"], slow=cfg["slow"],
                              stop_atr=cfg["stop_atr"])
    if kind == "mahyst":
        return hysteresis_ma_state(df, fast=cfg["fast"], slow=cfg["slow"],
                                   band=cfg["band"])
    X = build_all(df, mkt)
    sc = rule_score(X, cfg)
    return state_from_score(sc, cfg["enter"], cfg["enter"], cfg["exit_band"])
