"""
FROZEN A-SHARE STRATEGIES - self-contained, deployment copy.

This file reproduces exactly the pieces of the research code that the frozen
strategies use. It is deliberately dependency-light (numpy + pandas only) and
contains no research-only machinery. It is fully independent of strategy.py (the US file) and of ashare_strategy.py / ashare2_strategy.py (the 1-500 and 501-1000 batches); nothing is shared between them, so none can break another.

DO NOT EDIT THESE DEFINITIONS. Each frozen configuration is identified by the
SHA-256 recorded in reports/batchcn3_freeze.json. Changing anything here changes
the emitted signal and invalidates the out-of-sample test that was run against it.

Semantics (identical to the research harness):
  state[t] in {+1 = BULLISH, -1 = BEARISH, 0 = NEUTRAL}
  state[t] depends only on bars <= t. It is a pure function of the price history,
  which is why the monitor can recompute the whole path every run and never needs
  to trust a stored position.

Contents
--------
  48 entries, all from the third A-share batch (batchcn3, 成交额 1001-2000 -> 878 analysed), generated from
  reports/batchcn3_freeze.json. Rule version: batch-freeze-v1.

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
    "SH600072": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "f0af4c99a0b345feec1ed65041176031645d8fa6b8bbc5b3d5a590a6d3cb136e",
    },
    "SH600161": {
        "kind": "gate",
        "spec": "gate_sma|n150|d5|b0.05",
        "gate_type": "sma",
        "gate_n": 150,
        "dwell": 5,
        "band": 0.05,
        "sha256": "31dc34c3f9035aefaf8b0bc01ff94748dd72dd29ffda4512bcb842e13798e1d3",
    },
    "SH600415": {
        "kind": "rule",
        "spec": "F1_volstate|u0.35|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "3b9d3ae0e56182103dc9f19cffabe40df9e87fb49cbb6936b971486cfbea8000",
    },
    "SH600436": {
        "kind": "gate",
        "spec": "gate_sma|n250|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 20,
        "band": 0.05,
        "sha256": "015ca490874828c6215d1aad5954c066876da575518302496b4253543e4fce69",
    },
    "SH600726": {
        "kind": "gate",
        "spec": "gate_sma|n200|d10|b0.0",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.0,
        "sha256": "bd88e960ed199e051615ce5402f5e0ef15596f883cd9212f9173dfb387f98574",
    },
    "SH600758": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "d694980659ceaa2bc90cacefcbf954866b5b947dc02d3fefda862f9498a50f0e",
    },
    "SH600838": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "c547d36361a82b5baa9e62ee11f53546b0ab45647e71a79305a1148c7defc056",
    },
    "SH600845": {
        "kind": "gate",
        "spec": "gate_sma|n250|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 250,
        "dwell": 20,
        "band": 0.05,
        "sha256": "7fe8cf9ff9fb32bf3b71b9108d6fde63850be8a991a990f1a32929d6c263ab61",
    },
    "SH600885": {
        "kind": "gate",
        "spec": "gate_sma|n150|d20|b0.05",
        "gate_type": "sma",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.05,
        "sha256": "76bba4a5c58c79d6c61f17bf48623ca9f03f95a67751b3b4dc96a1a49d800cb6",
    },
    "SH600901": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.02,
        "sha256": "fd6e48155ee94d92e906df3d15528576792f910f57d75c60fde7e8ae3f5f81ca",
    },
    "SH601595": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "5cd76a2100089cc05e5bc764e10f138bc9185bf9cdc77c593c73a64309b7bca2",
    },
    "SH601633": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "1c87130a19112bca7f2ec1129887e074e76bbc560b4499eabd3f675c5237fc02",
    },
    "SH603171": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "sha256": "8bfb7c088ff624be9f1eb3c7922d953df30dc7797a7cf6b722eab2a2bb72e963",
    },
    "SH603185": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.15|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "031bf4b07b9c8d5a4c892e91b546f52a7d3eafedd38b3e1b611512929833ddbe",
    },
    "SH603318": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "5461a8ca00a71c6b3af77ecd8b6bc0ba7d048ed500ce2a79a5809aea22ee13e0",
    },
    "SH603669": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "8fc6b51d2497768986972e7298a815135c2e931daeac5bacfb1432d573d90daa",
    },
    "SH603800": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "12d7e3910347715841b13ccf58da6667074cd9f8fef3bbd1dbba3aa05e92b4c0",
    },
    "SH603890": {
        "kind": "gate",
        "spec": "gate_sma|n200|d5|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 5,
        "band": 0.05,
        "sha256": "2913043c1141839de2840b9f908fa0aff10c32b7eae484f6dd01826057dc2948",
    },
    "SH605177": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.2",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.2,
        "sha256": "49abe31731219ee8b2d05e5415bc4eb5d1d12f5db5d5bd481cac7e77076598aa",
    },
    "SH605196": {
        "kind": "donch",
        "spec": "donch|n20|t5.0",
        "entry_n": 20,
        "atr_mult": 5.0,
        "sha256": "caaff8335274eb639e3e2d95f76604a6ee40f529f72d30b2c08d9d6865b6cc38",
    },
    "SH688158": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st8.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 8.0,
        "sha256": "8eebf3a047b12c15e700d11755fc17396e9ff5be66f2f1c2ce711e32f49ef753",
    },
    "SH688375": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.5,
        "exit_band": 0.0,
        "sha256": "3b13f3250c155e8abdc31960ac4a5cbaa817d968e565d2ca7f575d4a7564d7ce",
    },
    "SH688383": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.02,
        "sha256": "7664cb2b2c0561ed022b20d4afec0d091a6d1b2c86499b65412b096f0730c9b8",
    },
    "SZ000967": {
        "kind": "donch",
        "spec": "donch|n100|t2.0",
        "entry_n": 100,
        "atr_mult": 2.0,
        "sha256": "e6162f06a6b0e8f05aed42678319422a5573882fab30a29ce68c93e7c8d260c6",
    },
    "SZ002128": {
        "kind": "donch",
        "spec": "donch|n20|t5.0",
        "entry_n": 20,
        "atr_mult": 5.0,
        "sha256": "65998226d01aafb0d96a9184f0cfe24afa3b08c71abd1a016f7ed48c13f6e1f5",
    },
    "SZ002158": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.1,
        "sha256": "a437524d74a860cdf8e5d2929f9e9136d8558492ee08934317be404973f8b9de",
    },
    "SZ002165": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "sha256": "69e2db51a131b5cf1aafb2cfe1639eca69ab7bade87ba3120ac62442921bd1be",
    },
    "SZ002180": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "4a5f4f13a66709785d0d3da0f233b6c335f9f426f542933005aa4f5cbd76c601",
    },
    "SZ002237": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "dc0ed34d8c78b57d41f5ed25fb6058bdb1202e609da8f628dd4f8a20f72e8c18",
    },
    "SZ002379": {
        "kind": "donch",
        "spec": "donch|n100|t5.0",
        "entry_n": 100,
        "atr_mult": 5.0,
        "sha256": "fbb506fc1fd04493cc781e887cc77a981f7be666bb6fb4765bb8ccbca525be40",
    },
    "SZ002385": {
        "kind": "matrend",
        "spec": "matrend|f50|s200|st8.0",
        "fast": 50,
        "slow": 200,
        "stop_atr": 8.0,
        "sha256": "22e77334f7f3365e9406a04a81264ccfdddb75234f1e63840c51c864b6c9eec2",
    },
    "SZ002544": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.15|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.15,
        "exit_band": 0.0,
        "sha256": "f9ba856eaddc89e939e56f0b48b61e6800e5bf413ab3febf91a35683fd35ae7d",
    },
    "SZ002759": {
        "kind": "rule",
        "spec": "F3_chop|u0.35|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "2ef2202aa2b84239c44b37d591dff73cf92d4909314eeff049b55cb225a25d55",
    },
    "SZ003001": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d0|b0.0",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.0,
        "sha256": "9369702048fae2f4868cad07bf28ec7986c49d5179accb5ddca3291b07b8b4e8",
    },
    "SZ300001": {
        "kind": "gate",
        "spec": "gate_sma|n200|d0|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.05,
        "sha256": "39cbf025e4671ce5b521e934eae28e3ffa6b0d46a59b6d106ec53f2902ad68fe",
    },
    "SZ300015": {
        "kind": "matrend",
        "spec": "matrend|f20|s100|st8.0",
        "fast": 20,
        "slow": 100,
        "stop_atr": 8.0,
        "sha256": "d3ed49e66808c0b45704468876ced83ad17a3d6084d8235d1d70b4642a098494",
    },
    "SZ300065": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "sha256": "3a433138407647a7f228e00019bf41be19f3e19acdff48aa9236569954456aef",
    },
    "SZ300069": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "sha256": "9420da65e9a35c5980d435537f0af84b205709ad147db7d442f5631a01482131",
    },
    "SZ300100": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "adf0fb8258f759f18f2b6bafa22c7fae1e82f201edc1fe83a0057e733be5da52",
    },
    "SZ300102": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "b5d6775cd4bb011597e5ef118fdbec582cb0d1f5399d983f8fa0b5a25e6923d4",
    },
    "SZ300137": {
        "kind": "gate",
        "spec": "gate_sma|n200|d0|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.05,
        "sha256": "97797c597154dd0c8e51e6517f93cedcd11a53dd159a86c8eb992ead0e320d18",
    },
    "SZ300257": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.02,
        "sha256": "a7e9c4b1dc473ed86292bf782d3062c0141fabcf53666db8211a7d6d15f30374",
    },
    "SZ300290": {
        "kind": "rule",
        "spec": "F1_volstate|u0.25|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("vol_regime", -1.0), ("adx_pct", 1.0), ("trend_regime", 1.0)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "e9ef7fb70b1591cb7ac2b9d106a15ce99b1323806a8caa0d38d0b1385edf3662",
    },
    "SZ300736": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d0|b0.0",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 0,
        "band": 0.0,
        "sha256": "fbac3d334d5c6264412ae8bace248ed11a9857b14583773a6157e6371d312929",
    },
    "SZ300779": {
        "kind": "rule",
        "spec": "E3_drawdown|u0.25|e0.0",
        "family": "statistical",
        "block": "statistical",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dd_252", 1.0), ("du_252", -1.0), ("time_since_hi", -0.5)],
        "enter": 0.25,
        "exit_band": 0.0,
        "sha256": "e71cdbb517c0ea0d6420aec119a5c66277465f9ee1d47c5a588e11cb4ae8bf9b",
    },
    "SZ300898": {
        "kind": "rule",
        "spec": "A2_ma_slope|u0.5|e0.0",
        "family": "trend",
        "block": "trend",
        "norm": "z",
        "norm_win": 252,
        "terms": [("sma20_slope", 1.0), ("sma50_slope", 1.0), ("sma200_slope", 1.0), ("sma20_accel", 0.5)],
        "enter": 0.5,
        "exit_band": 0.0,
        "sha256": "b665f212ff3ca851c84ec4dcc79d9b9d9a479239907405e8513878805247a0b3",
    },
    "SZ301013": {
        "kind": "rule",
        "spec": "F3_chop|u0.35|e0.0",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "130a1b6b835311238862054d3af573ba399f78d3d89ec478b794bed627778e21",
    },
    "SZ301306": {
        "kind": "rule",
        "spec": "C4_donchian|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_ll55", 1.0), ("dist_hh55", 1.0), ("bars_since_ll20", -0.5)],
        "enter": 0.35,
        "exit_band": 0.0,
        "sha256": "11461cfffdbe1988af353b0e111348ca9b827daa5e289d693d0b98a8a0d5a9e6",
    },
}

SYMBOLS = sorted(FROZEN.keys())

# Chinese names are carried along purely so Slack messages can say something
# readable. They are metadata -- no strategy reads them.
NAMES = {
        "SH600072": "中船科技",
        "SH600161": "天坛生物",
        "SH600415": "小商品城",
        "SH600436": "片仔癀",
        "SH600726": "华电能源",
        "SH600758": "辽宁能源",
        "SH600838": "上海九百",
        "SH600845": "宝信软件",
        "SH600885": "宏发股份",
        "SH600901": "江苏金租",
        "SH601595": "上海电影",
        "SH601633": "长城汽车",
        "SH603171": "税友股份",
        "SH603185": "弘元绿能",
        "SH603318": "水发燃气",
        "SH603669": "灵康药业",
        "SH603800": "洪田股份",
        "SH603890": "春秋电子",
        "SH605177": "东亚药业",
        "SH605196": "华通线缆",
        "SH688158": "优刻得-W",
        "SH688375": "国博电子",
        "SH688383": "新益昌",
        "SZ000967": "盈峰环境",
        "SZ002128": "电投能源",
        "SZ002158": "汉钟精机",
        "SZ002165": "红宝丽",
        "SZ002180": "奔图科技",
        "SZ002237": "恒邦股份",
        "SZ002379": "宏桥控股",
        "SZ002385": "大北农",
        "SZ002544": "普天科技",
        "SZ002759": "ST天际",
        "SZ003001": "中岩大地",
        "SZ300001": "特锐德",
        "SZ300015": "爱尔眼科",
        "SZ300065": "海兰信",
        "SZ300069": "金利华电",
        "SZ300100": "双林股份",
        "SZ300102": "乾照光电",
        "SZ300137": "先河环保",
        "SZ300257": "开山股份",
        "SZ300290": "ST荣科",
        "SZ300736": "百邦科技",
        "SZ300779": "惠城环保",
        "SZ300898": "熊猫乳品",
        "SZ301013": "利和兴",
        "SZ301306": "西测测试"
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
