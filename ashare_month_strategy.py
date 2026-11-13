"""
FROZEN A-SHARE STRATEGIES - ONE-MONTH BOOK (deployment copy).

Scope
-----
The 58 A-share symbols that passed the pre-registered OOS test under the
**one-month horizon**: a 15% move only counts as a trend if it is reachable
within 21 trading bars of the leg's start pivot. Selection rule `mx-freeze-v1`
(horizon 21); the freeze record is reports/batchcnb_freeze.json.

This is a SEPARATE book from the three anytime-15% A-share jobs. It is fully independent of strategy.py (US) and of ashare_strategy.py / ashare2_strategy.py / ashare3_strategy.py (the three anytime-15% A-share books); nothing is shared between them, so none can break another.

Why a separate file
-------------------
The three earlier A-share books were selected against the ORIGINAL ground truth
(15% at any time). Mixing both books in one module would let a one-month symbol
silently inherit an anytime label downstream, and the books would share a
watermark file. They stay separate: this module, ashare_month_monitor.py,
state/ashare_month_state.json and its own workflow.

What the horizon does and does not change
-----------------------------------------
It does NOT change the position path. HORIZON is a property of the *scoring*
layer (which ZigZag legs count as ground truth, and the exact null model), not
of the state machine, so build_state() below is bit-identical to the research
harness's state for the same config - verified bar by bar for all 58 symbols
against batch_freeze.rebuild_state() on the local snapshots (src/_cnm_emit.py).
What it DOES change is the label attached to a finished leg: a leg that took
more than `horizon` bars to reach 15% is "no 15% in 21 bars", not "SUCCESS".

DO NOT EDIT THESE DEFINITIONS. Each frozen configuration is identified by the
SHA-256 recorded in reports/batchcnb_freeze.json. Changing anything here changes the emitted
signal and invalidates the out-of-sample test that was run against it.

Semantics (identical to the research harness):
  state[t] in {+1 = BULLISH, -1 = BEARISH, 0 = NEUTRAL}
  state[t] depends only on bars <= t. It is a pure function of the price history,
  which is why the monitor can recompute the whole path every run and never needs
  to trust a stored position.

Contents
--------
  58 entries, all from the A-share one-month batch (batchcnb: the cn+cn2+cn3 union of 1,660 names re-screened with a 21-bar horizon; 58 qualified), generated from
  reports/batchcnb_freeze.json. Rule version: mx-freeze-v1 (horizon 21).

Strategy kinds present here:
  "rule"     weighted sum of causally normalised features -> hysteresis thresholds
             (structure / statistical / regime / volatility feature blocks)
  "gate"     sign of a slow regime gate with minimum dwell     (structural)
  "donch"    Donchian breakout with an ATR trailing stop       (structural)

Prices are Tencent forward-adjusted (qfq) daily bars, which is what the research
ran on. The strategies are scale-invariant (every term is a ratio, a difference
of ratios, or a rolling rank), so a later re-adjustment of the qfq series does
not move the state path.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 1e-12

# The horizon that defines the book. Kept next to the configs so a reader cannot
# mistake this module for an anytime-15% one.
HORIZON = 21          # trading bars, one month
MOVE_THRESHOLD = 0.15

# ---------------------------------------------------------------------------
# Frozen configurations. Rule version: mx-freeze-v1 (horizon 21).
# ---------------------------------------------------------------------------
FROZEN = {
    "SH600103": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "4f82c4b828b385f29b6b97fafd0d52217c614b1c91b34d4ae9f29f646272a78e",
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
        "tier": 2,
        "sha256": "fd03fdaec783134ff601726c2a5e3ebbf35f97b15c79fa32cb2ed4575663e836",
    },
    "SH600183": {
        "kind": "gate",
        "spec": "gate_sma|n200|d10|b0.0",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.0,
        "tier": 2,
        "sha256": "8628f447a4b9fabcfe186ed58a5d5a639baaaa1d3243062b737738d0668c29c3",
    },
    "SH600219": {
        "kind": "gate",
        "spec": "gate_sma|n100|d20|b0.0",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "55462bd65b0b1b8d388162e526eccdb1c1ced968a59c465357cab56f51e85f27",
    },
    "SH600360": {
        "kind": "donch",
        "spec": "donch|n55|t5.0",
        "entry_n": 55,
        "atr_mult": 5.0,
        "tier": 2,
        "sha256": "a34953947319a2acb1908abfa9c67847a017bfac9bc726dca4db0960081eb019",
    },
    "SH600362": {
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
        "sha256": "f4f368373a65cea22a227faaca66e0472145fae146bb4b9112a61f8298aea766",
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
        "tier": 2,
        "sha256": "ff919509b78a03dfac501204f0c73b22881eeac7ef7f4ee2e977a2395c1483de",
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
        "tier": 2,
        "sha256": "547c6db8dd9eaac08a855e1955ddff2306e9cf37253ef5a622e0b23eb74d4f86",
    },
    "SH600838": {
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
        "sha256": "5ed3c219365deaa4e9f9c53d177779f6f6a027400216cd79c489b4940833bae4",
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
        "tier": 2,
        "sha256": "669989aea173138f92b7f44abb495c6735acf94edfd017a650cdce4308c053bb",
    },
    "SH601225": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d10|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.02,
        "tier": 3,
        "sha256": "f816ba5a9b4ff8ce769da0b4e4154b0cc51e5070667403043d5ce6c29374dd7e",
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
        "tier": 2,
        "sha256": "f6d8fd87bfa870c9f998720d7c9627dd4dbd6d653abc55d1445f075feafefbcd",
    },
    "SH603032": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.1",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.1,
        "tier": 3,
        "sha256": "c876c0242b8820fb77861b6ea2e13df1d0f56b999390d2d776d50d5c8eb64ecb",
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
        "tier": 2,
        "sha256": "22e092885e5e202c9d1e51155b0adf117e00ec8b495474f3e572fcc6b8cf78c0",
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
        "tier": 2,
        "sha256": "b8bf215a9ad0b4cbe82232519b0e732fefaa95f12408a864be2cd0ae931650f6",
    },
    "SH603353": {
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
        "sha256": "3cd3d5c1f92d6d1e44c561a0c10bf45cfe0174b47c1f805cd528655d113f66f4",
    },
    "SH603618": {
        "kind": "donch",
        "spec": "donch|n100|t3.0",
        "entry_n": 100,
        "atr_mult": 3.0,
        "tier": 2,
        "sha256": "2cd7a732d4437076dc803d86603b1229624eb7883f6ce51d24e2ef2fff4b58c3",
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
        "tier": 2,
        "sha256": "1b72bde3ba33e45be85e695df8d3c80acc8bf1bb427f8d0fc6558e6240277064",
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
        "tier": 2,
        "sha256": "f58aa5cf11f9dc3f7d4988337b18969ddbf85be39150b4a91c1f014ea0bd6690",
    },
    "SH603990": {
        "kind": "rule",
        "spec": "F3_chop|u0.35|e0.2",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "tier": 3,
        "sha256": "62798f5f1dbd3f653dec7a49e09bc792cee23e07c10eb5edbb3555b771dc23dd",
    },
    "SH688012": {
        "kind": "gate",
        "spec": "gate_sma|n150|d20|b0.0",
        "gate_type": "sma",
        "gate_n": 150,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "cbb2d05bdc03d34c7b35c028f7f0b3ab3bef919810e3d9bc31d777996986306d",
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
        "tier": 2,
        "sha256": "b2bb5f835819ba936b4e1d1ae7c3cf3be3d6b7fab125a3da87ab1edb9b3885a3",
    },
    "SH688068": {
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
        "sha256": "770547c67056b632ddf674795ef200220ff1f997053811393658ed84210c406f",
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
        "tier": 2,
        "sha256": "a3ec668249dddf2179ef4dcb341d41dc592e6f1396d880a0f0d437fabbe8b710",
    },
    "SH688202": {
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
        "sha256": "9485ad6226e5f7bf745a265a509e3b8b23316222bece586f3017b59c8176ef2a",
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
        "tier": 2,
        "sha256": "f32408742a10c2cdd7047aa6563ed1a688ccabe516833b596e2f6a8b2410f7ca",
    },
    "SH688262": {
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
        "sha256": "61fc78a352a85b1d8c49c8aed82c8a6fff1162fed4a933de3261b5f02f17a5d6",
    },
    "SH688308": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d20|b0.02",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.02,
        "tier": 3,
        "sha256": "831a1295ad617548d648b99eb9e74d7cdc72f1aa42f9fd1a4510902845bf462c",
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
        "tier": 2,
        "sha256": "4b2eb0a0f7a4f39c5bf94af7d7a4166e80e4f0a1900830a6ec6d3daf0704afb9",
    },
    "SH688375": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d0|b0.0",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 0,
        "band": 0.0,
        "tier": 2,
        "sha256": "db92b0b9a18602adc908db37e5b08d01d67dceabe96cab9b2d6f2138e65df4db",
    },
    "SZ000967": {
        "kind": "donch",
        "spec": "donch|n100|t2.0",
        "entry_n": 100,
        "atr_mult": 2.0,
        "tier": 2,
        "sha256": "e903cf9c60d9289284b452a8318630cf5891d6a0569dddf6f036d922ed6161a5",
    },
    "SZ001212": {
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
        "sha256": "cd08d067cd1f35f99cabf3cdde91ecb51114e95c8210bfdba2b7016876d86857",
    },
    "SZ001267": {
        "kind": "gate",
        "spec": "gate_ratio|n150|d0|b0.02",
        "gate_type": "ratio",
        "gate_n": 150,
        "dwell": 0,
        "band": 0.02,
        "tier": 2,
        "sha256": "8a688061ea17befd3fbc83b8cb50603b95e854d9cff89020229bfc3087c29523",
    },
    "SZ002115": {
        "kind": "donch",
        "spec": "donch|n100|t2.0",
        "entry_n": 100,
        "atr_mult": 2.0,
        "tier": 2,
        "sha256": "d7f885983a5a3541ca8fdf4cf14f000022a2e00e092e3f504b9dcf235a7a99e2",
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
        "tier": 2,
        "sha256": "6c8a7ce984a79febe587f895319ffaa0adf60b5d9ccf9b80d8e0672f03eeab6c",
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
        "tier": 2,
        "sha256": "39f3f52c5919fe388cd6bdadb1094b71d5272795aae2be2553b826c4fb20b6a0",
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
        "tier": 3,
        "sha256": "e4af05ccd36f6c1c703fc587250e3fe8abafcd6b0bb0ee0d06969f34d32eb46f",
    },
    "SZ002703": {
        "kind": "donch",
        "spec": "donch|n100|t5.0",
        "entry_n": 100,
        "atr_mult": 5.0,
        "tier": 2,
        "sha256": "20896776a29a48bfcc9611728392e5c4047c4781215928a72a1a800fc6b94079",
    },
    "SZ002730": {
        "kind": "donch",
        "spec": "donch|n100|t3.0",
        "entry_n": 100,
        "atr_mult": 3.0,
        "tier": 2,
        "sha256": "839cb2ac9fa9d31f6491c77f087a05d4977e32d685ebbaa52ad7b114811eafda",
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
        "tier": 2,
        "sha256": "37abf5ecba829ed3215f2a5e65146050a90b83d704637871a8c010cdc5a70c18",
    },
    "SZ002787": {
        "kind": "gate",
        "spec": "gate_sma|n200|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 200,
        "dwell": 10,
        "band": 0.05,
        "tier": 3,
        "sha256": "31074275da3b537b86c464d4771c002adf04ff03c3d32e865b45ecd7d3824c12",
    },
    "SZ002792": {
        "kind": "gate",
        "spec": "gate_ratio|n100|d5|b0.02",
        "gate_type": "ratio",
        "gate_n": 100,
        "dwell": 5,
        "band": 0.02,
        "tier": 3,
        "sha256": "15a3787b1edb62bd7dd5e1ef156576df4f27f403ba8c882ed32eb20300c5f44d",
    },
    "SZ300042": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "tier": 2,
        "sha256": "69b58bf0e92443addcfc990dec55e715c2240f01855367ab78e40b37bb135cf7",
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
        "tier": 2,
        "sha256": "4c4d800896e97f98ccaffbbb4beb0e74013128468d64b85f13dcc9db491e2ef6",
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
        "tier": 2,
        "sha256": "83478d0f38d7a116bb1c4801d3657d90f010c85b6cf5532dcc1546b465e96eee",
    },
    "SZ300163": {
        "kind": "gate",
        "spec": "gate_sma|n100|d10|b0.05",
        "gate_type": "sma",
        "gate_n": 100,
        "dwell": 10,
        "band": 0.05,
        "tier": 2,
        "sha256": "54cc1f3c053b5e1ec2bdd784a1d82c7215d81fda3eed8732d9b077ae1d59e6be",
    },
    "SZ300244": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.0",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 2,
        "sha256": "4b740b7c6434658f6598a5bedad81b92488430d0e70ba74a1d8e1f974641e6ec",
    },
    "SZ300274": {
        "kind": "gate",
        "spec": "gate_ratio|n200|d20|b0.0",
        "gate_type": "ratio",
        "gate_n": 200,
        "dwell": 20,
        "band": 0.0,
        "tier": 3,
        "sha256": "acedd2932436fb0cd76a76343c1e2bcef80e34a1924d3e535d68072f5d542694",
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
        "tier": 2,
        "sha256": "9a4deb742f017db18609c7fb9b64506651d876648a5c6cfbbb6334e1fe71c6f4",
    },
    "SZ300570": {
        "kind": "donch",
        "spec": "donch|n100|t2.0",
        "entry_n": 100,
        "atr_mult": 2.0,
        "tier": 2,
        "sha256": "fbed31e00fed9e39d4d2062a2f4a134d059b967e3f720c6f0da1c745d2b7b02c",
    },
    "SZ300759": {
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
        "sha256": "097095b48720060279619aae01765ee2d10299996dd8fc3e41dfee6ed9b8492c",
    },
    "SZ300927": {
        "kind": "rule",
        "spec": "C1_breakout|u0.35|e0.2",
        "family": "structure",
        "block": "structure",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("dist_hh55", 1.0), ("dist_hh20", 1.0), ("new_hi20", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "tier": 2,
        "sha256": "f036af5642436facbaa4e3fffc95be2eacc6223f60dc99c1be153daad892952c",
    },
    "SZ300936": {
        "kind": "rule",
        "spec": "B4_expansion|u0.35|e0.0",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("range_expansion", 1.0), ("atr_norm_slope", -0.5), ("bb_bw_slope", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "09fedf76db46a8bbc968b3001e0d1d455e692af578e05c8fe9a84b969c455700",
    },
    "SZ301013": {
        "kind": "rule",
        "spec": "F3_chop|u0.35|e0.2",
        "family": "regime",
        "block": "regime",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("chop20", -1.0), ("trend_regime", 1.0), ("adx_regime", 1.0)],
        "enter": 0.35,
        "exit_band": 0.2,
        "tier": 2,
        "sha256": "bcee365cb30f4cb9818912a58ed5abc3a0f3a51ffef7600fd8742db9a222f90c",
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
        "tier": 2,
        "sha256": "fde8219f2f90059c7254409c64636b3ec3b757ac2d0ad95934e25ff5e8ca0b2f",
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
        "tier": 2,
        "sha256": "40766d4b1c20fa47d5dc0a102931d5c21958af287f2fc22e1d4f761ceeeefa5b",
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
        "tier": 2,
        "sha256": "9326c7d96645fe30755984b23df1de20e8d46a39bd04711434b74f2e8b5a8a0f",
    },
    "SZ301321": {
        "kind": "rule",
        "spec": "B4_expansion|u0.35|e0.0",
        "family": "volatility",
        "block": "volatility",
        "norm": "rank",
        "norm_win": 252,
        "terms": [("range_expansion", 1.0), ("atr_norm_slope", -0.5), ("bb_bw_slope", 1.0)],
        "enter": 0.35,
        "exit_band": 0.0,
        "tier": 3,
        "sha256": "89e7ba180af0753f86dd71a5f8e1219917ce3d337297a6ad6a67682685d08353",
    },
}

SYMBOLS = sorted(FROZEN.keys())

# Chinese names are carried along purely so Slack messages can say something
# readable. They are metadata -- no strategy reads them.
NAMES = {
        "SH600103": "青山纸业",
        "SH600157": "永泰能源",
        "SH600183": "生益科技",
        "SH600219": "南山铝业",
        "SH600360": "华微电子",
        "SH600362": "江西铜业",
        "SH600415": "小商品城",
        "SH600613": "神奇制药",
        "SH600838": "上海九百",
        "SH601218": "吉鑫科技",
        "SH601225": "陕西煤业",
        "SH601595": "上海电影",
        "SH603032": "德新科技",
        "SH603171": "税友股份",
        "SH603318": "水发燃气",
        "SH603353": "和顺石油",
        "SH603618": "杭电股份",
        "SH603667": "五洲新春",
        "SH603669": "灵康药业",
        "SH603990": "麦迪科技",
        "SH688012": "中微公司",
        "SH688020": "方邦股份",
        "SH688068": "热景生物",
        "SH688090": "瑞松科技",
        "SH688202": "美迪西",
        "SH688256": "寒武纪",
        "SH688262": "国芯科技",
        "SH688308": "欧科亿",
        "SH688368": "晶丰明源",
        "SH688375": "国博电子",
        "SZ000967": "盈峰环境",
        "SZ001212": "中旗新材",
        "SZ001267": "汇绿生态",
        "SZ002115": "三维通信",
        "SZ002158": "汉钟精机",
        "SZ002165": "红宝丽",
        "SZ002465": "海格通信",
        "SZ002703": "浙江世宝",
        "SZ002730": "电光科技",
        "SZ002759": "ST天际",
        "SZ002787": "华源控股",
        "SZ002792": "通宇通讯",
        "SZ300042": "朗科科技",
        "SZ300065": "海兰信",
        "SZ300069": "金利华电",
        "SZ300163": "先锋新材",
        "SZ300244": "迪安诊断",
        "SZ300274": "阳光电源",
        "SZ300475": "香农芯创",
        "SZ300570": "太辰光",
        "SZ300759": "康龙化成",
        "SZ300927": "江天化学",
        "SZ300936": "中英科技",
        "SZ301013": "利和兴",
        "SZ301123": "奕东电子",
        "SZ301128": "强瑞技术",
        "SZ301306": "西测测试",
        "SZ301321": "翰博高新"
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
def volatility_block(df: pd.DataFrame) -> pd.DataFrame:
    """range_expansion, atr_norm_slope, bb_bw_slope - exactly as computed during research."""
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    a14 = atr(df, 14)
    f["atr14_norm"] = a14 / (c + EPS)
    f["atr_norm_slope"] = f["atr14_norm"].pct_change(10)
    ma = c.rolling(20, min_periods=20).mean()
    sd = c.rolling(20, min_periods=20).std(ddof=0)
    up, lo = ma + 2.0 * sd, ma - 2.0 * sd
    bw = (up - lo) / (ma + EPS)
    f["bb_bw_slope"] = bw.pct_change(10)
    h, l = df["high"], df["low"]
    f["range20_norm"] = (h.rolling(20, min_periods=20).max() -
                         l.rolling(20, min_periods=20).min()) / (c + EPS)
    f["range_expansion"] = (f["range20_norm"] /
                            (f["range20_norm"].rolling(60, min_periods=60).mean() + EPS))
    return f


BLOCKS = {"statistical": statistical_block,
          "volatility": volatility_block,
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
