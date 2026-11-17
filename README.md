# stock-signal-workbuddy — bullish / bearish alerts via Slack DM

## CURRENT STATE — four-band books (2026-11-17 onward)

Every monitored symbol now comes from ONE roster with FOUR band gates. A band is
a scoring clock — how far the price must travel and how many trading bars it gets
— and each symbol is judged on the strongest band it passes.

| band | move | window | gate | monitored |
|---|---|---:|---|---:|
| X | 11% | ≤5 bars | >90% | 477 |
| M | 15% | ≤15 bars | >90% | 241 |
| A | 15% | ≤21 bars | >80% | 124 |
| B | 15% | 22–33 bars | >80% | 105 |

**947 symbols monitored in total** (751 A-share + 196 US). Bands are not mutually
exclusive: 433 symbols pass more than one and are watched on the strongest.

| job | symbols | files | schedule (UTC) |
|---|---:|---|---|
| US post-close | 196 | `us_band_monitor.py`, `us_band_strategy.py`, `state/us_band_state.json` | `00:30` Tue–Sat |
| A-share post-close | 751 | `ashare_band_monitor.py`, `ashare_band_strategy.py`, `state/ashare_band_state.json` | `16:00` + `19:00` weekdays |
| US intraday (close − 1 h) | 196 | `us_intraday_alert.py` → `us_band_strategy.py` | 15:00/16:30/18:00 UTC |
| US after-hours (close + 1 h) | 196 | `us_afterhours_alert.py` → `us_band_strategy.py`, `state/us_afterhours_state.json` | 19:00/21:00/22:30 UTC Tue–Sat |
| A-share intraday (close − 1 h) | 751 | `ashare_intraday_alert.py` → `ashare_band_strategy.py` | 01:30 + 03:30 UTC |

The intraday jobs sample **one hour before the close** (14:00 CST / 15:00 ET
target, sleeping towards it when a slot lands early); the US after-hours job
samples **one hour after the close** (17:00 ET target) with the confirmed final
bar plus the live after-hours print next to the invalidation level. The
after-hours price never enters the state machine — the frozen strategies were
validated on regular-session daily bars; `band_lines.py` supplies the shared
message block (trend start date, trading days, per-band OOS success rate) used
by all three alert channels.

Two support files are generated, never hand-edited:

* `band_profile.py` — per symbol: watch band, threshold, window, median bars to
  11%/15%, and the OOS success count of every band. Built by
  `src/_h33_bands_emit.py` from `reports/BAND_ROSTER.csv`.
* the two `*_band_strategy.py` modules — every frozen config, with the feature
  library copied verbatim from the research sources. Built by
  `src/_band_emit.py` from `src/_band_body.tmpl`, and verified **bar by bar**
  against the research harness (751/751 and 196/196 identical).

Thirteen of the 947 score a **market-context** term (relative strength to the
broad index, broad-market trend, VIX percentile). They are not special-cased in
the books — `ctx.py` builds the four index series and the monitors hand them to
`build_state`, so those symbols are scored exactly as the research harness scored
them. The series are per market: SPY/QQQ/IWM/^VIX for the US book and
SH000300/SZ399006/SH000852 plus a derived CNVIX for the A-share book, because a
US close on date D lands hours after the Shanghai close on date D. The frame is
downloaded only when a context symbol is actually evaluated — four extra requests
on a book of 751.


Every alert carries: symbol, direction, start date, this leg's trading days, the
historical median bars to 11%/15%, and the band-matched OOS success rate (★ marks
the watch band). Only state CHANGES are pushed; the first run seeds watermarks
and posts nothing.

### Retired on 2026-11-17

The six single-criterion books that used to run here were removed together with
their monitors, strategy modules, watermarks and workflows:

| book | symbols | why it went |
|---|---:|---|
| `strategy.py` (US anytime 15%) | 34 | superseded by the four-band US book |
| `us_month_strategy.py` (US one-month) | 11 | same, superset roster |
| `ashare_strategy.py` / `2` / `3` (A-share anytime 15%) | 38 / 40 / 48 | superseded by the four-band A-share book |
| `ashare_month_strategy.py` (A-share one-month) | 58 | same, superset roster |

Their content is still in git history (`git log --all -- strategy.py`). Everything
below this line describes those retired books and is kept as the record of how the
candidates were selected — it is **not** the current deployment.

---

## Historical record: the retired single-criterion books

Two independent daily GitHub Actions jobs ran in one repo. Each watched symbols
whose frozen strategies qualified on an untouched out-of-sample test and sent a
**Slack direct message** the moment a bullish or bearish trend **started** or
**ended**.

| job | symbols | market | files | schedule (UTC) |
|---|---:|---|---|---|
| US | 34 | NYSE / NASDAQ | `monitor.py`, `strategy.py` | `23:00` weekdays |
| A-share | 38 | Shanghai / Shenzhen | `ashare_monitor.py`, `ashare_strategy.py` | `09:00` + `12:00` weekdays |

---

## ⚠️ Read this before you rely on it

The 34 symbols below qualified *mechanically* on the untouched OOS test, but the
batch-wide audits say this is what coin-flipping looks like:

| batch | symbols | searched configs | VAL-clean obs / expected | OOS qualifiers | OOS obs / expected by chance |
|---|---:|---:|---:|---:|---:|
| 1 | 5 | — | — | 0 | — |
| 2 | 45 | 19,035 | 441 / 474.15 = **0.93** | 5 | 5 / 4.95 = **1.01** |
| 3 | 405 | 171,315 | 5,073 / 5,242.44 = **0.97** | 29 | 29 / 29.53 = **0.98** |
| cn (A-share) | 439 | 185,697 | 4,378 / 5,704.52 = **0.77** | 38 | 38 / 35.89 = **1.06** |

Batch 3 qualified 29 symbols where 29.53 would be expected from random signs —
i.e. **fewer than chance**. Most of these strategies make only **one or two**
directional calls over a five-year window, and their exact null probability is
0.50 (one call, right direction = coin flip) or 0.25 (two).

Including batch cn, **894 symbols have been screened across four batches and not
one finished meaningfully above chance.** The A-share batch is the only one whose
observed count exceeds its expectation (1.06), and eight symbols either side of 36
is exactly the noise you get from a search of 185,697 configurations.

So treat this monitor as **a state tracker for a specific frozen rule**, not as a
validated trading signal. It will faithfully tell you "this rule just flipped
bearish" — it will not tell you the market is about to fall. Every message carries
the model id so you always know which rule spoke.

---

## What is monitored

| symbol | frozen strategy | family | config SHA-256 (first 16) |
|---|---|---|---|
| ACI | `E3_drawdown|u0.15|e0.0` | statistical | `e1fddf71e2f6d0c3` |
| ADBE | `gate_ratio|n200|d0|b0.02` | structural | `cf86f0dde1be7bd7` |
| ADI | `gate_sma|n50|d10|b0.05` | structural | `f9c44417aed1eee6` |
| AI | `E3_drawdown|u0.25|e0.0` | statistical | `7b3d8fdd3589e98c` |
| ASTS | `E3_drawdown|u0.25|e0.0` | statistical | `b601ff17877275b8` |
| ATYR | `gate_sma|n250|d0|b0.0` | structural | `3151b8ec4891ef71` |
| BYND | `matrend|f50|s200|st8.0` | structural | `93dbfd8bf8f447fc` |
| C | `matrend|f50|s200|st8.0` | structural | `0bfaecab2f6ffee0` |
| CAG | `gate_sma|n100|d20|b0.05` | structural | `0ce6062640cd34a3` |
| CHTR | `mahyst|f100|s250|b0.08` | structural | `e91f91a680a82d64` |
| CIEN | `gate_sma|n50|d0|b0.05` | structural | `0063eeb07a97d867` |
| CNQ | `gate_ratio|n200|d20|b0.0` | structural | `fe31828d5779f9cc` |
| ENPH | `E3_drawdown|u0.25|e0.0` | statistical | `4120da2f87b5700a` |
| FCX | `F1_volstate|u0.35|e0.1` | regime | `5e8cac3973ee500b` |
| FIS | `E3_drawdown|u0.15|e0.0` | statistical | `e7a4ab0ee9cd4185` |
| FISV | `gate_ratio|n100|d10|b0.0` | structural | `400a088cc64bc8c5` |
| GM | `gate_sma|n200|d20|b0.05` | structural | `1873d620914e9fbc` |
| IOVA | `F1_volstate|u0.25|e0.0` | regime | `c939a106f5647f64` |
| IRM | `E3_drawdown|u0.25|e0.0` | statistical | `1e35ad8bae38e1d1` |
| JNJ | `gate_ratio|n150|d10|b0.02` | structural | `5268d7e07906c1fd` |
| LCID | `gate_sma|n250|d10|b0.05` | structural | `bf0dc4acfd0284ea` |
| MRVL | `matrend|f50|s200|st8.0` | structural | `67a400b84853a293` |
| MS | `gate_ratio|n200|d10|b0.02` | structural | `bbcd96511a116148` |
| MT | `gate_ratio|n100|d20|b0.02` | structural | `5abdee9561251e8a` |
| NKE | `gate_sma|n250|d10|b0.05` | structural | `22fee8a78a623494` |
| ON | `C4_donchian|u0.35|e0.1` | structure | `6fa6cf174958f307` |
| ORCL | `E3_drawdown|u0.25|e0.1` | statistical | `8f7a816b515064b8` |
| RGTI | `C4_donchian|u0.35|e0.1` | structure | `d974102318ddb026` |
| ROKU | `gate_sma|n200|d20|b0.05` | structural | `d306c4a2815251aa` |
| ROST | `gate_ratio|n100|d20|b0.02` | structural | `a092c8ac626a046b` |
| SHEL | `gate_ratio|n150|d10|b0.02` | structural | `fe342c2b3c8adcbd` |
| SNAP | `gate_ratio|n150|d10|b0.02` | structural | `b01099158db90d5f` |
| TTD | `F1_volstate|u0.25|e0.0` | regime | `e5458cd7a28ae6be` |
| VOD | `matrend|f50|s200|st8.0` | structural | `643d7dcb835c91e4` |

Full hashes are in `strategy.py`. They originate from `reports/batch_freeze.json`
(batch 1+2) and `reports/batch3_freeze.json` (batch 3).

These definitions are **frozen**. `strategy.py` is a verified byte-for-byte
behavioural copy of the research code: over 5 years x 34 symbols (~1254 bars
each) it reproduces the research state path with **0 differing bars**. Do not edit it —
changing it invalidates the out-of-sample result that was measured against it.

---

### Current state — snapshot taken 2026-09-29

```
python monitor.py --status
```

```
ACI   2026-09-28  BEARISH   since 2025-07-01 (312 bars)  model=E3_drawdown|u0.15|e0.0
ADBE  2026-09-28  BEARISH   since 2024-04-16 (614 bars)  model=gate_ratio|n200|d0|b0.02
ADI   2026-09-28  BULLISH   since 2025-05-23 (337 bars)  model=gate_sma|n50|d10|b0.05
AI    2026-09-28  BEARISH   since 2025-12-08 (201 bars)  model=E3_drawdown|u0.25|e0.0
ASTS  2026-09-28  NEUTRAL   flat since 2025-11-20 (212 bars)  model=E3_drawdown|u0.25|e0.0
ATYR  2026-09-28  BEARISH   since 2025-09-15 (260 bars)  model=gate_sma|n250|d0|b0.0
BYND  2026-09-28  BEARISH   since 2025-07-22 (298 bars)  model=matrend|f50|s200|st8.0
C     2026-09-28  BULLISH   since 2025-04-04 (371 bars)  model=matrend|f50|s200|st8.0
CAG   2026-09-28  BEARISH   since 2023-07-18 (802 bars)  model=gate_sma|n100|d20|b0.05
CHTR  2026-09-28  BEARISH   since 2025-07-25 (295 bars)  model=mahyst|f100|s250|b0.08
CIEN  2026-09-28  BEARISH   since 2026-06-05 (78 bars)  model=gate_sma|n50|d0|b0.05
CNQ   2026-09-28  BULLISH   since 2025-08-13 (282 bars)  model=gate_ratio|n200|d20|b0.0
ENPH  2026-09-28  NEUTRAL   flat since 2025-10-31 (226 bars)  model=E3_drawdown|u0.25|e0.0
FCX   2026-09-28  NEUTRAL   flat since 2026-02-17 (154 bars)  model=F1_volstate|u0.35|e0.1
FIS   2026-09-28  BEARISH   since 2024-11-05 (473 bars)  model=E3_drawdown|u0.15|e0.0
FISV  2026-09-28  BEARISH   since 2025-04-23 (358 bars)  model=gate_ratio|n100|d10|b0.0
GM    2026-09-28  BULLISH   since 2024-02-27 (648 bars)  model=gate_sma|n200|d20|b0.05
IOVA  2026-09-28  BULLISH   since 2026-07-21 (48 bars)  model=F1_volstate|u0.25|e0.0
IRM   2026-09-28  NEUTRAL   flat since 2025-12-10 (199 bars)  model=E3_drawdown|u0.25|e0.0
JNJ   2026-09-28  BULLISH   since 2025-04-04 (371 bars)  model=gate_ratio|n150|d10|b0.02
LCID  2026-09-28  BEARISH   since 2022-10-10 (994 bars)  model=gate_sma|n250|d10|b0.05
MRVL  2026-09-28  BULLISH   since 2025-03-07 (391 bars)  model=matrend|f50|s200|st8.0
MS    2026-09-28  BULLISH   since 2024-02-12 (658 bars)  model=gate_ratio|n200|d10|b0.02
MT    2026-09-28  BULLISH   since 2024-11-05 (473 bars)  model=gate_ratio|n100|d20|b0.02
NKE   2026-09-28  BEARISH   since 2023-08-30 (771 bars)  model=gate_sma|n250|d10|b0.05
ON    2026-09-28  NEUTRAL   flat since 2026-09-25 (1 bars)  model=C4_donchian|u0.35|e0.1
ORCL  2026-09-28  NEUTRAL   flat since 2026-02-04 (162 bars)  model=E3_drawdown|u0.25|e0.1
RGTI  2026-09-28  NEUTRAL   flat since 2026-04-14 (115 bars)  model=C4_donchian|u0.35|e0.1
ROKU  2026-09-28  BULLISH   since 2024-10-09 (492 bars)  model=gate_sma|n200|d20|b0.05
ROST  2026-09-28  BULLISH   since 2025-06-18 (320 bars)  model=gate_ratio|n100|d20|b0.02
SHEL  2026-09-29  BULLISH   since 2025-04-10 (368 bars)  model=gate_ratio|n150|d10|b0.02
SNAP  2026-09-28  BULLISH   since 2026-09-28 (0 bars)  model=gate_ratio|n150|d10|b0.02
TTD   2026-09-28  NEUTRAL   flat since 2026-07-28 (43 bars)  model=F1_volstate|u0.25|e0.0
VOD   2026-09-28  BULLISH   since 2026-06-29 (63 bars)  model=matrend|f50|s200|st8.0
```

These are *open* trends. Four of the five have been held for 200–600 bars, which
is what "one directional call over a long window" looks like in practice.

---

## How it decides

The strategy emits `state[t] ∈ {+1 BULLISH, -1 BEARISH, 0 NEUTRAL}`, computed
only from bars up to `t`.

```
prev != +1 and cur == +1   ->  BULLISH START on bar t
prev == +1 and cur != +1   ->  BULLISH END   on bar t
prev != -1 and cur == -1   ->  BEARISH START on bar t
prev == -1 and cur != -1   ->  BEARISH END   on bar t
```

Entry price = close of the start bar, exit price = close of the end bar. Both are
only knowable after that bar's close — hence the post-close schedule.

**The whole state path is recomputed from 5 years of history on every run.** The
job never trusts a stored position, so a missed run, a replaced runner or a fresh
clone still recovers the exact start date and entry price of any open trend. The
only persisted thing is the per-symbol watermark in `state/state.json`.

---

## Message format

Trend start:

```
🔺 ACI — BULLISH trend STARTED
• Symbol: ACI
• Direction: BULLISH
• Start date: 2025-07-01
• Entry price (close): 21.64
• Model: `E3_drawdown|u0.15|e0.0`
```

Trend end:

```
🔻 ASTS — BULLISH trend ENDED
• Symbol: ASTS
• Direction: BULLISH
• Start date: 2025-06-13  →  End date: 2025-11-20
• Entry 38.37 → Exit 50.70
• Move over the trend: +32.13% (SUCCESS)
• Bars held: 111
• Model: `E3_drawdown|u0.25|e0.0`
```

`🔺` = bullish, `🔻` = bearish. The label is `SUCCESS` (≥15% with the trend),
`FAILURE` (≥15% against it) or `PARTIAL` (anything else).

---

## Setup (about 10 minutes)

### 1. Slack app + bot token

Messages are sent **as a DM to you**, not to a channel. An incoming webhook
cannot do this — a webhook is bound to one channel at creation time — so this
uses a bot token and the Web API instead.

1. **api.slack.com → Your Apps → Create New App → From scratch** → name it
   `Trend Monitor`, pick your workspace.
2. **OAuth & Permissions → Scopes → Bot Token Scopes**, add:
   - `chat:write` — send messages
   - `im:write` — open the DM conversation
   - `users:read` and `users:read.email` — resolve `rayhewei@gmail.com` to a user id

   If you would rather not grant the email scopes, put your Slack **member id**
   (`U…`, from your Slack profile → ⋮ → Copy member ID) into the `SLACK_USER`
   secret instead, and drop `users:read.email`.
3. **OAuth & Permissions → Install to Workspace** → allow.
4. Copy the **Bot User OAuth Token** — it starts with `xoxb-`.

Test it locally before wiring it into GitHub:

```bash
export SLACK_BOT_TOKEN='xoxb-...'
export SLACK_USER='rayhewei@gmail.com'   # optional, defaults to this
python monitor.py --dry-run --backfill 500 --symbols ASTS
```

Drop `--dry-run` once the preview looks right and the messages land in your DMs.

### 2. Create the GitHub repo and push — one command

The local repo is **already initialised and committed** (`main`, 2 commits). From
the workspace root, with a PAT in hand:

```powershell
cd D:\Software\WorkBuddy\Stock
.\deploy_monitor.ps1 -Token <PAT> -SlackToken <xoxb-...> -User rayhewei
```

That single command creates the private repo, writes the secrets, pushes `main`,
and fires a dry-run. The GitLab/GitHub token travels in an `http.extraheader`, so
it is never written into `.git/config`. Omit `-SlackToken` to set the secrets by
hand later.

The PAT must be a **fine-grained** one scoped to this repo, with:

| permission | level | why |
|---|---|---|
| Contents | Read and write | push code |
| **Workflows** | **write** | push `.github/workflows/*.yml` — this permission has no read option and is easy to miss; without it GitHub rejects the push with *"refusing to allow a Personal Access Token to create or update workflow without `workflow` scope"* |
| Actions | Read and write | trigger the run |
| Secrets | Read and write | write `SLACK_BOT_TOKEN` |

Click-by-click instructions for both tokens: **`GET_CREDENTIALS.md`** in the
parent folder.

<details><summary>Manual equivalent</summary>

```bash
cd stock-signal-workbuddy
git remote add origin https://github.com/rayhewei/stock-signal-workbuddy.git
git push -u origin main
```

To attribute the commits to yourself instead of `trend-monitor <monitor@local>`:

```bash
git config user.name  "<your name>"
git config user.email "<your email>"
git commit --amend --reset-author --no-edit
```

</details>

### 3. Add the secrets

**Settings → Secrets and variables → Actions → New repository secret**

| name | value | required |
|---|---|---|
| `SLACK_BOT_TOKEN` | the `xoxb-…` token from step 1 | yes |
| `SLACK_USER` | `rayhewei@gmail.com` | no — the monitor already defaults to it |

### 4. Verify

**Actions → stock-signal-workbuddy → Run workflow** with `dry_run = true`. The log prints
every message it *would* have sent. Then run it again with `dry_run` unchecked and
a `backfill` of e.g. `400` to replay recent transitions into your DMs.

If the log shows `slack setup failed permanently: users.lookupByEmail:
missing_scope`, the bot token is missing one of the scopes in step 1.

> The very first scheduled run posts **nothing** — it only initialises the
> watermark. This is deliberate: otherwise a fresh repo would dump five years of
> history into your channel at once. Use `--backfill N` (or the workflow input) if
> you actually want that.

---

## Schedule

`0 23 * * 1-5` — 23:00 UTC every weekday.

GitHub cron is UTC and ignores DST, so a single fixed UTC time is not enough on
its own. 23:00 UTC is **19:00 New York in summer** and **18:00 New York in
winter**, i.e. always at least two hours after the 16:00 ET close. On market
holidays the job runs, finds no new bar, and posts nothing.

**Observed start times are later than the cron value.** GitHub queues scheduled
workflows rather than firing them to the second, and on 2026-09-30 and 2026-10-01
both scheduled runs actually began at ~01:55 UTC (~2h 55m late):

| run | created (UTC) | California | New York | newest bar seen |
|-----|---------------|-----------|----------|-----------------|
| #5  | 2026-09-30T01:54:58Z | 2026-09-29 18:54 PDT | 21:54 EDT | 2026-09-29 |
| #6  | 2026-10-01T01:55:27Z | 2026-09-30 18:55 PDT | 21:55 EDT | 2026-09-30 |

The delay does not cost a day: it lands roughly 6 hours after the 13:00 PT close
**on the same US calendar date**, so a flip detected Wednesday evening still
arrives Wednesday evening. Expect notifications around **19:00 Pacific /
22:00 Eastern**, not 16:00 PT.

---

## Where the data comes from

The job has **no local price database**. On every run `monitor.py` calls the
Yahoo chart API with `range=5y&interval=1d&includeAdjustedClose=true&events=div,split`
for each of the 34 symbols, rebuilds the whole state path from bar 1, and then
only inspects bars strictly after the stored watermark. Two consequences:

* prices are **always freshly pulled**, including split/dividend-adjusted history
  (that is why BYND and LCID show reverse-split-adjusted entry prices);
* a bar that Yahoo publishes late is simply picked up on the next run — the
  watermark advances only to the last bar actually received, so nothing is lost,
  it is delayed by one day at most.

`state/state.json` holds nothing but the per-symbol watermark and the cached
Slack DM channel id.

---

## Running locally

```bash
pip install -r requirements.txt

export SLACK_BOT_TOKEN='xoxb-...'
export SLACK_USER='rayhewei@gmail.com'   # optional; this is the default

python monitor.py --status           # current state of each symbol, no sending
python monitor.py --dry-run          # preview what today's run would send
python monitor.py --backfill 400     # replay transitions in the last 400 bars
python monitor.py --symbols ACI ADI  # subset
python monitor.py                    # the real run (uses the watermark)
```

Exit codes, if you ever need to debug a red run: `0` = fine, `1` = Slack setup
failed permanently (bad token or missing scope — nothing was sent and no
watermark moved), `2` = no bot token in the environment at all.

---

## Files

| file | role |
|---|---|
| `monitor.py` | fetch → rebuild state → detect transitions → DM via Slack API → advance watermark |
| `strategy.py` | **frozen** strategy definitions; verified identical to the research code |
| `state/state.json` | per-symbol watermark + cached Slack user/DM ids, committed back by the workflow |
| `.github/workflows/stock-signal-workbuddy.yml` | the schedule and the commit-back step |
| `ashare_monitor.py` | the A-share twin of `monitor.py`: Tencent fetch → rebuild → detect → DM → watermark |
| `ashare_strategy.py` | **frozen** A-share strategies; verified bar-for-bar identical to the research code |
| `state/ashare_state.json` | per-symbol A-share watermark, committed back by the workflow |
| `.github/workflows/ashare-trend-monitor.yml` | the A-share schedule (two slots) and its commit-back step |
| `requirements.txt` | numpy + pandas only — no ML stack needed to run this |

---

## Operational notes

- **Missed runs are safe.** Because the path is recomputed, a gap produces the same
  transitions on the next run, just later.
- **Failed fetches do not lose events.** The watermark is per symbol, and a symbol
  whose fetch failed keeps its old watermark, so its transition is picked up next run.
- **Branch protection.** The commit-back step pushes with `GITHUB_TOKEN`. If your
  default branch is protected, either allow the `github-actions[bot]` to push or
  drop the commit step and persist the watermark elsewhere (Actions cache, S3, etc.).
- **Late or revised bars.** Yahoo occasionally restates a day. Since the state path
  is recomputed from the full history, a restatement can change an already-reported
  transition. The watermark prevents re-posting it.
- **Adding a symbol.** Add its frozen config to `strategy.py`. Do not change an
  existing one.


---
---

# Part II — A-share monitor (38 symbols)

`ashare_monitor.py` + `ashare_strategy.py`, wired to
`.github/workflows/ashare-trend-monitor.yml`. Switched on 2026-10-08.

Everything in Part I about *how* it decides (recompute the whole causal state path
each run, compare against a per-symbol watermark, DM each transition, never trust
a stored position) applies word for word here. What follows is only what is
different.

## ⚠️ Same warning, restated for China

| batch | symbols searched | configs searched | OOS qualifiers | expected by chance | observed / expected |
|---|---:|---:|---:|---:|---:|
| cn | 439 | 185,697 | **38** | 35.89 | **1.06** |

* **Tier 1 = 0 symbols.** Not one config passed both robustness gates (exact null
  P ≤ 0.10 and ≥ 60% clean under ±1-month window shifts).
* The OOS test produced 1,680 completed segments across the batch:
  288 SUCCESS / 1,181 PARTIAL / 211 FAILURE. Of the non-successes **84.8% were
  PARTIAL** — the direction was usually right, the entry came late or the exit
  came early. Same failure mode as all three US batches.
* Most qualifiers made exactly one OOS call (exact null P = 0.50, a coin flip) or
  two (0.25). Only SH600105 reached 0.125.
* The strategies are **not** guaranteed distinct: the 38 symbols landed on
  **27 distinct configurations** (structural=27  structure=4  statistical=3  trend=2  regime=2). Two symbols sharing
  a spec are not running identical strategies — rule features are 252-day rolling
  ranks and gates are price-relative bands, both self-scaling per symbol — but
  this is why "each stock uses a different strategy" is not something the pipeline
  optimised for.

Read it as: *this specific frozen rule flipped* — not *this stock will move*.

## What is monitored

Codes are Tencent-style (`SH`/`SZ` + 6 digits). Family is the research family the
config came from; "OOS segments" is how many completed trend legs the strategy
made in the untouched 2024-12 → 2026-09 out-of-sample window — i.e. **how much
evidence there is**, which for most of these is very little.

| symbol | name | family | frozen config | OOS segments | exact null P | config SHA-256 (first 16) |
|---|---|---|---|---:|---:|---|
| SH600089 | 特变电工 | structural | `matrend|f10|s50|st8.0` | 2 | 0.250 | `12e4dcef4bc0e31e` |
| SH600105 | 永鼎股份 | trend | `A3_momentum|u0.15|e0.2` | 3 | 0.125 | `4bc863dda8eb1dc7` |
| SH600383 | 金地集团 | structural | `matrend|f50|s200|st8.0` | 1 | 0.500 | `29673849c2c43a9c` |
| SH600585 | 海螺水泥 | structural | `matrend|f50|s200|st8.0` | 1 | 0.500 | `76c7bf2b4382fe8a` |
| SH600667 | 太极实业 | regime | `F1_volstate|u0.35|e0.0` | 1 | 0.500 | `1c5f542e5a74ecaf` |
| SH601086 | 国芳集团 | regime | `F1_volstate|u0.25|e0.0` | 1 | 0.500 | `c96a1bd4df1acee3` |
| SH601208 | 东材科技 | structural | `gate_ratio|n200|d20|b0.02` | 1 | 0.500 | `1ee5731b2ac75644` |
| SH601218 | 吉鑫科技 | structure | `C1_breakout|u0.35|e0.2` | 1 | 0.500 | `f7591015014af91e` |
| SH603002 | 宏昌电子 | structural | `mahyst|f100|s250|b0.08` | 1 | 0.500 | `3edc18eb120b9929` |
| SH603588 | 高能环境 | structural | `gate_ratio|n150|d20|b0.02` | 1 | 0.500 | `86200050b71e93f1` |
| SH603618 | 杭电股份 | structural | `donch|n100|t3.0` | 2 | 0.250 | `e83bce48d9dad5ee` |
| SH603626 | 科森科技 | structural | `donch|n100|t3.0` | 1 | 0.500 | `851d623726e99581` |
| SH603667 | 五洲新春 | structure | `C1_breakout|u0.35|e0.2` | 1 | 0.500 | `b48d1c1bfcbd4a36` |
| SH603993 | 洛阳钼业 | statistical | `E3_drawdown|u0.15|e0.0` | 1 | 0.500 | `890ad5dd426fec9b` |
| SH688120 | 华海清科 | structural | `gate_sma|n100|d20|b0.05` | 1 | 0.500 | `551512b452f716d7` |
| SH688167 | 炬光科技 | structural | `gate_ratio|n200|d0|b0.02` | 1 | 0.500 | `5abf7cc47a4f72f3` |
| SH688200 | 华峰测控 | structural | `gate_ratio|n200|d20|b0.02` | 1 | 0.500 | `dae2652805a9056e` |
| SH688202 | 美迪西 | structural | `gate_sma|n200|d20|b0.05` | 1 | 0.500 | `612d5831fef4cb77` |
| SH688256 | 寒武纪 | statistical | `E3_drawdown|u0.25|e0.0` | 1 | 0.500 | `5d6fb8956fd8c578` |
| SH688300 | 联瑞新材 | structural | `gate_sma|n200|d10|b0.05` | 1 | 0.500 | `91651130fcf9b0fe` |
| SH688519 | 南亚新材 | structural | `gate_ratio|n100|d20|b0.0` | 1 | 0.500 | `66d45beb4cd955fb` |
| SZ000002 | 万科Ａ | statistical | `E3_drawdown|u0.15|e0.0` | 1 | 0.500 | `4e13c6c7fce4af69` |
| SZ000792 | 盐湖股份 | trend | `A2_ma_slope|u0.35|e0.0` | 2 | 0.250 | `07fda24567cfccb4` |
| SZ000858 | 五粮液 | structural | `matrend|f20|s100|st5.0` | 2 | 0.250 | `fe1b12feba6808fb` |
| SZ002008 | 大族激光 | structural | `gate_sma|n250|d0|b0.05` | 1 | 0.500 | `dffe89b2a91cedc6` |
| SZ002142 | 宁波银行 | structural | `gate_sma|n200|d0|b0.0` | 1 | 0.500 | `99a74f92044a1784` |
| SZ002353 | 杰瑞股份 | structural | `gate_sma|n200|d20|b0.05` | 1 | 0.500 | `f7e05bbacc73d1b5` |
| SZ002371 | 北方华创 | structural | `gate_ratio|n100|d20|b0.02` | 1 | 0.500 | `2d6116fa55ce7bbb` |
| SZ002407 | 多氟多 | structural | `gate_ratio|n200|d20|b0.02` | 1 | 0.500 | `9e4d6056a72c913e` |
| SZ002821 | 凯莱英 | structural | `gate_ratio|n200|d20|b0.0` | 1 | 0.500 | `ef26553e2c983f08` |
| SZ002851 | 麦格米特 | structural | `gate_sma|n200|d10|b0.05` | 1 | 0.500 | `f48d7ad462e29855` |
| SZ300209 | 行云科技 | structural | `matrend|f20|s100|st8.0` | 1 | 0.500 | `01323d5946247d2b` |
| SZ300285 | 国瓷材料 | structural | `gate_sma|n100|d10|b0.05` | 1 | 0.500 | `2bc83a0faf1419e1` |
| SZ300438 | 鹏辉能源 | structural | `matrend|f20|s100|st8.0` | 2 | 0.250 | `ed5b08af4d5e4ba4` |
| SZ300475 | 香农芯创 | structure | `C1_breakout|u0.35|e0.0` | 2 | 0.250 | `dc82de86fdc6a343` |
| SZ300570 | 太辰光 | structural | `donch|n100|t2.0` | 1 | 0.500 | `f2b1fe8f36607134` |
| SZ301099 | 雅创电子 | structural | `gate_ratio|n200|d0|b0.02` | 1 | 0.500 | `dc3b471ed579d45c` |
| SZ301128 | 强瑞技术 | structure | `C1_breakout|u0.35|e0.0` | 1 | 0.500 | `bea15c8a86cd8240` |

## Current state — snapshot taken 2026-10-08

| | symbols |
|---|---:|
| 🔺 bullish | 20 |
| 🔻 bearish | 8 |
| ➖ neutral | 10 |
| **total** | **38** |

Taken from the `--snapshot` run that started monitoring. From then on only
*changes* are pushed. (2026-10-08 was the first trading day after the National
Day holiday; the snapshot therefore reflects a market that had been closed for
a week.)

## Verification done before it was switched on

Nothing went live until all three of these were clean:

| check | result |
|---|---|
| deployment copy vs research pipeline, offline, bar for bar, 38 symbols | **38/38 identical, 0 differing bars** |
| SHA-256 of every frozen config vs `batchcn_freeze.json` | **38/38 match** |
| live Tencent re-fetch vs the offline snapshot, aligned by date | **38/38 identical on the whole overlap** (1,180–1,212 bars each), **zero price drift** |

The third one is the one that matters. The offline check only proves two pieces of
code agree when fed the same file; the live check proves the monitor in GitHub
Actions — pulling `web.ifzq.gtimg.cn` from a US IP, reverse-paginating the 640-row
cap, rebuilding from bar 1 — lands on exactly the state path that was tested out
of sample. Both were clean before the first message was ever sent.

## Schedule

```
- cron: '0 9 * * 1-5'      # 17:00 CST
- cron: '0 12 * * 1-5'     # 20:00 CST
```

Shanghai and Shenzhen close at 15:00 CST = 07:00 UTC and China has no DST, so a
fixed UTC hour stays fixed all year. Two slots rather than one because GitHub's
scheduler routinely starts cron jobs late (the US job has been queueing ~3 h);
the second slot is a free retry, since the watermark means it posts nothing if
the first already ran. The slots were also picked to stay clear of the US job's
`23:00` so the two never race on a push.

Chinese holidays need no special-casing: no trading means no new bar, the
watermark does not move, and when the market reopens **every bar since the
watermark is replayed in one go** — so a holiday costs latency, never a signal.
The first trading day after the 2026 National Day week (2026-10-08) behaved exactly
this way in the snapshot run.

## Where the data comes from

No local price database. Every run pulls each symbol fresh from

```
https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600519,day,S,E,640,qfq
```

**Forward-adjusted (前复权) daily bars**, with two gotchas that were found the hard
way during research:

1. **the endpoint silently caps at 640 rows** and returns the *most recent* 640 of
   the requested range, whatever count you ask for. The monitor therefore
   paginates *backwards* — each page's earliest date becomes the next page's end
   date — which is how it gets the full ~1,210-bar history in 3 requests.
2. **the history starts at 2021-09-30 on purpose.** Several machines use
   `adjust=False` EMAs, whose value at bar *t* depends on every earlier bar, so
   truncating the window would drift the path (and hence the signal) away from
   the one that was verified. Appending new bars cannot change older bars, so
   this stays exact forever; it just costs one extra page every few years.

Row layout is `[date, open, close, high, low, volume]`.

**Prices in the messages are qfq prices, not the raw quote.** A qfq series is
re-based whenever a dividend goes ex, so after an ex-date the historical prefix is
rescaled and the numbers you see will differ from what your broker showed that
day. Every feature these strategies use is a ratio *inside* the same series, so a
rescaling shifts nothing except ratios that straddle the ex-date itself, and those
recover once the rolling window rolls past it. This is the same property the US
half has with Yahoo's adjusted close.

## Running locally

```bash
pip install -r requirements.txt

export SLACK_BOT_TOKEN='xoxb-...'
export SLACK_USER='rayhewei@gmail.com'   # optional; this is the default

python ashare_monitor.py --status           # current state of all 38, sends nothing
python ashare_monitor.py --dry-run          # preview what today's run would send
python ashare_monitor.py --backfill 20      # replay transitions in the last 20 bars
python ashare_monitor.py --snapshot         # one summary DM, then park every watermark
python ashare_monitor.py --seed             # set watermarks without posting anything
python ashare_monitor.py --symbols SH600089 SZ000002   # subset
```

`--snapshot` is how this was brought up: it posted one summary DM (so the Slack
path was proven end to end) and parked all 38 watermarks at the latest bar in the
same step, so from then on only new transitions are reported.

## Message format (A-share)

```
🔺 *[A股] 北方华创 SZ002371 — BULLISH trend STARTED*
• 标的 Symbol: *北方华创 SZ002371*
• 方向 Direction: *BULLISH*（多头）
• 起始日 Start date: *2026-08-20*
• 入场价 Entry (close, 前复权): 402.15
• 模型 Model: `gate_ratio|n100|d20|b0.02`
```

An END event additionally carries the span, exit price, signed move and its
SUCCESS / PARTIAL / FAILURE label, plus how many bars the leg lasted. The model id
is always there — with 38 symbols on 27 configurations you need to know which
rule spoke.


# Part III — A-share monitor, batch 2 (40 symbols: turnover ranks 501-1000)
================================================================================

Batch `cn2` pushed the same pre-registered pipeline (`batch-freeze-v1`) over the
A-share universe ranked 501-1000 by turnover. It is a third independent job in
this repository: it imports nothing from either of the other two, keeps its own
watermark file, and has its own concurrency group.

| job | file | state file | symbols | cron (UTC) |
|---|---|---|---|---:|
| US, 34 symbols | `strategy.py` / `monitor.py` | `state/state.json` | 34 | `23:00` Mon-Fri |
| A-share part II | `ashare_strategy.py` / `ashare_monitor.py` | `state/ashare_state.json` | 38 | `09:00`, `12:00` Mon-Fri |
| **A-share part III** | **`ashare2_strategy.py` / `ashare2_monitor.py`** | **`state/ashare2_state.json`** | **40** | **`10:00`, `13:00` Mon-Fri** |

## ⚠️ The warning applies identically here — read it before trusting a signal
--------------------------------------------------------------------------------

Nothing below is a trading recommendation, and this batch is the weakest of the
three to lean on.

* **Tier 1 = 0.** Not one of the 40 symbols qualified on a configuration that
  survived both the exact null-model test (`null_p <= 0.10`) and the boundary
  perturbation check. They are Tier 2 (33) or Tier 3 (7) picks,
  which means "best available", not "proven".
* **Observed 45 vs expected 36.25 (ratio 1.24).** That looks like the first
  positive excursion across all four batches, and on its own it is not nothing.
  It is also the 4th attempt, so across-batch selection eats most of it: pooling
  all four batches gives 117 vs 106.63, **z = 1.27** (one-sided p ~ 0.10).
* **The sharpest counter-argument is in the table.** Of the 40 symbols,
  **32 carry `null_p = 0.500`** — they completed exactly ONE out-of-sample segment and got it right. A strategy with real predictive edge
  should show multi-segment symbols whose `null_p` falls well below 0.5. What is
  here instead is mostly single coin flips that came up heads.
* **A selection bias I cannot remove.** The universe was defined from a
  2026-10-09 turnover ranking while every backtest ends 2026-09-30, so
  "take ranks 501-1000" uses two days of information from after the test window.
  Part of the 1.24 may simply be that.

What this job is: a faithful, deterministic tracker of a frozen rule's state.
What it is not: evidence those rules predict anything.

## What is monitored
--------------------------------------------------------------------------------

500 tickers were ranked; 431 survived data sufficiency (>= 1000 bars; 2 were
unreachable Beijing-exchange codes and 69 listed less than five years ago). Those
431 produced **45 QUALIFIED**, and **40 ship here**:

> **Five qualified symbols are deliberately NOT here** — SH600383, SH603667,
> SH688202, SZ301099, SZ301128 appear in both A-share batches (the rankings were
> snapshotted on different days). Their frozen config and sha256 are identical in
> both runs, so watching them twice would emit every alert twice. They already
> run in Part II.

Strategy kinds among the 40: 24 distinct configurations. Note that "one unique
strategy per stock" is **not** what the pipeline optimises for — each symbol
independently picks the best rule for itself under
`batch-freeze-v1`, and ties are allowed.

| strategy kind | symbols |
|---|---:|
| structural (`gate` / `donch` / `matrend`) | 16 |
| statistical (`E3_drawdown`) | 7 |
| regime (`F1_volstate` / `F3_chop`) | 11 |
| structure (`C1_breakout`) | 4 |
| trend (`A2_ma_slope`) | 2 |

## Verification done before it was switched on
--------------------------------------------------------------------------------

Three checks, all clean, in this order:

1. **Deployment copy vs research pipeline**, local snapshot, bar for bar —
   `40/40 identical, 0 differing bars` (`reports/_cn_verify_deploy_cn2.txt`).
   Batch II was re-verified after the shared emitter was refactored: still
   `38/38`, 0 differing bars.
2. **SHA-256** of every frozen entry — `40/40` match `batchcn2_freeze.json`.
3. **Live Tencent pull**, aligned by date against the verified path —
   `40/40` symbols, **total differing bars 0**, **max price drift 0.000000**,
   overlap 1029-1212 bars each, 2 new bars each. Check 3 is the one that matters:
   it proves the process running in Actions — different IP, reverse pagination to
   beat the 640-row cap, recomputing from bar 1 — lands on the same path that the
   out-of-sample test was run against, rather than merely being the same code.

Two additions were needed to make this possible, both in the shared emitter
`src/_cn_emit.py` so both batches stay identical:

* `regime_block` gained **`adx_regime`** and **`chop20`**, which the `F3_chop` and
  `F1_volstate` rules read. Batch II's emitted file was re-verified after this —
  its 38 entries are byte-identical, only the unused columns appeared.
* The monitor tries **two Tencent hosts**. During this batch's data collection
  `web.ifzq.gtimg.cn` started answering with the WAF's 501 page while
  `ifzq.gtimg.cn` kept working, so neither can be assumed reliable.

## Current state — snapshot taken 2026-10-09
--------------------------------------------------------------------------------

**8 bullish · 16 bearish · 16 neutral.** Per-symbol detail is in
`state/ashare2_state.json`; the snapshot DM posted at cutover listed each symbol
with the date its current regime opened.

## Schedule
--------------------------------------------------------------------------------

`cron: '0 10,13 * * 1-5'` = **18:00 and 21:00 CST** (Shanghai/Shenzhen close at
15:00 CST; no DST in China). Two slots because GitHub routinely starts cron jobs
late; the second is a free retry that costs nothing, since the per-symbol
watermark means a second run finds no new bars and posts nothing. The slots are
offset from the other two jobs on purpose: all three commit their watermark back,
and keeping them apart keeps those pushes from racing (they also rebase-retry).

Chinese holidays need no special handling — no new bar means no watermark
movement, and everything since the watermark is replayed in one go when trading
resumes. A holiday costs latency, never a signal.

## Where the data comes from
--------------------------------------------------------------------------------

Tencent `fqkline`, forward-adjusted (qfq), from **2021-09-30** — the same start
date the research used. The endpoint silently caps at 640 rows and returns the
MOST RECENT 640, so the client paginates backwards until a page comes back short.
Row layout is `[date, open, close, high, low, volume]`.

Starting from 2021 rather than "the last three years" is deliberate: several state
machines use `adjust=False` EMAs whose value at bar t depends on every earlier
bar, so a truncated window drifts the whole path. Appending new bars never
changes earlier bars, so this stays exact as time passes.

qfq prices are re-based when a dividend goes ex. Every feature these strategies
use is a ratio within the same series, so a re-basing moves nothing except ratios
straddling the ex-date, and those recover once the window rolls past — which is
why prices in messages are qfq prices, not the raw quote.

## Running locally
--------------------------------------------------------------------------------

```bash
pip install -r requirements.txt
export SLACK_BOT_TOKEN=xoxb-...
export SLACK_USER=U057TNKNXPW            # or an email

python ashare2_monitor.py --status                 # what each symbol is doing now
python ashare2_monitor.py --dry-run --backfill 20  # recent transitions, post nothing
python ashare2_monitor.py --snapshot               # one summary DM, seeds watermarks
python ashare2_monitor.py                          # normal: watermark -> now
```

`ashare2_strategy.py` is generated — edit nothing in it by hand. It comes from
`src/_cn2_export_strategy.py` off `reports/batchcn2_freeze.json`; the same shared
templates produce Part II's file.

## Message format
--------------------------------------------------------------------------------

Identical shape to Part II:

```
🔻 *[A股] 中国西电 SH601179 — BEARISH trend ENDED*
• 标的 Symbol: *中国西电 SH601179*
• 方向 Direction: *BEARISH*（空头）
• 区间 Span: 2026-06-24 → *2026-10-09*
• 价格 Entry 6.31 → Exit 6.90
• 涨跌 Move over the trend: -9.35% (PARTIAL)
• 持仓 Bars held: 71
• 模型 Model: `F3_chop|u0.35|e0.0`
```

The signed move is computed from the actual entry and exit closes of that leg, so
it is the realised move, not a forecast. Because these configurations mostly slice
choppily, expect a large share of PARTIAL outcomes and short legs — that is the
failure mode the research documented, not a bug in the monitor.

## The 40 symbols
--------------------------------------------------------------------------------

`Seg` is the number of completed out-of-sample segments; `null_p` is the exact
probability that a random sign sequence over the same segment boundaries would
also score 100% (lower = harder to explain by chance); `Tier` is the pre-registered
freeze tier.

| Symbol | Name | Family | Frozen config | Seg | null_p | Tier | SHA-256 |
|---|---|---|---|---:|---:|---:|---|
| SH600066 | 宇通客车 | structural | `gate_ratio|n150|d20|b0.02` | 2 | 0.250 | 2 | `373347c8c79aaa7d` |
| SH600096 | 云天化 | statistical | `E3_drawdown|u0.35|e0.0` | 1 | 0.500 | 2 | `386ed0259bead494` |
| SH600157 | 永泰能源 | regime | `F3_chop|u0.35|e0.0` | 1 | 0.500 | 2 | `d650f84d87e7ed03` |
| SH600343 | 航天动力 | structural | `gate_sma|n100|d10|b0.0` | 2 | 0.500 | 2 | `4026bac0de585d8c` |
| SH600426 | 华鲁恒升 | structural | `gate_ratio|n100|d0|b0.02` | 2 | 0.250 | 2 | `0f91a69217a4de86` |
| SH600588 | 用友网络 | statistical | `E3_drawdown|u0.15|e0.0` | 1 | 0.500 | 2 | `d81997a1e22e53da` |
| SH600613 | 神奇制药 | structure | `C1_breakout|u0.35|e0.0` | 1 | 0.500 | 2 | `f7b4c9d8c655747e` |
| SH600617 | 国新能源 | statistical | `E3_drawdown|u0.15|e0.0` | 1 | 0.500 | 3 | `05deed3e0e13b999` |
| SH600785 | 新华百货 | regime | `F1_volstate|u0.25|e0.1` | 1 | 0.500 | 3 | `76d5681465a42df9` |
| SH600967 | 内蒙一机 | structural | `donch|n100|t5.0` | 1 | 0.500 | 2 | `3ab8878019fe132e` |
| SH601126 | 四方股份 | regime | `F1_volstate|u0.25|e0.0` | 2 | 0.250 | 3 | `aa638c45fccc01dc` |
| SH601179 | 中国西电 | regime | `F3_chop|u0.35|e0.0` | 2 | 0.250 | 3 | `c47db60979def6d6` |
| SH601918 | 新集能源 | trend | `A2_ma_slope|u0.5|e0.0` | 2 | 0.250 | 2 | `8ae9f446bdc0acd8` |
| SH601991 | 大唐发电 | structural | `gate_sma|n200|d20|b0.05` | 1 | 0.500 | 2 | `c54de3ef63cf73e9` |
| SH603260 | 合盛硅业 | structural | `matrend|f50|s200|st8.0` | 1 | 0.500 | 2 | `d767efa099161764` |
| SH603345 | 安井食品 | statistical | `E3_drawdown|u0.15|e0.0` | 1 | 0.500 | 2 | `3ae5ce67585a7b4d` |
| SH603619 | 中曼石油 | statistical | `E3_drawdown|u0.15|e0.0` | 1 | 0.500 | 2 | `1cb61553e17c8a0a` |
| SH605577 | 龙版传媒 | regime | `F1_volstate|u0.35|e0.2` | 1 | 0.500 | 2 | `eb5873faeccf98bc` |
| SH688020 | 方邦股份 | structure | `C1_breakout|u0.35|e0.0` | 1 | 0.500 | 2 | `bd94ec5ea1fab334` |
| SH688027 | 国盾量子 | regime | `F1_volstate|u0.15|e0.0` | 3 | 0.125 | 2 | `91a84ec47857e8f6` |
| SH688090 | 瑞松科技 | statistical | `E3_drawdown|u0.15|e0.0` | 2 | 0.250 | 2 | `6bab2c1999cb5c9b` |
| SH688127 | 蓝特光学 | structural | `gate_sma|n250|d20|b0.05` | 1 | 0.500 | 2 | `ba4ea4c9069a6d20` |
| SH688257 | 新锐股份 | trend | `A2_ma_slope|u0.15|e0.0` | 2 | 0.500 | 2 | `3fae56f2f10456a8` |
| SH688268 | 华特气体 | structural | `gate_sma|n250|d10|b0.05` | 1 | 0.500 | 2 | `9b5eefad4646b0e6` |
| SH688308 | 欧科亿 | structural | `gate_ratio|n200|d10|b0.02` | 1 | 0.500 | 3 | `7002638ba43d74ec` |
| SH688322 | 奥比中光-W | regime | `F1_volstate|u0.25|e0.0` | 1 | 0.500 | 2 | `8128a1d4fdba484e` |
| SH688368 | 晶丰明源 | structure | `C1_breakout|u0.35|e0.0` | 1 | 0.500 | 2 | `63e29280c712f798` |
| SH688625 | 呈和科技 | structural | `gate_ratio|n150|d20|b0.02` | 1 | 0.500 | 2 | `21e820574184791a` |
| SZ000519 | 中兵红箭 | structural | `matrend|f10|s50|st8.0` | 1 | 0.500 | 2 | `0c820d863173b1ea` |
| SZ002271 | 东方雨虹 | statistical | `E3_drawdown|u0.15|e0.0` | 1 | 0.500 | 2 | `100b6f4efb84fd72` |
| SZ002429 | 兆驰股份 | regime | `F1_volstate|u0.25|e0.1` | 1 | 0.500 | 3 | `f0ff54e4430f6397` |
| SZ002465 | 海格通信 | structure | `C1_breakout|u0.35|e0.0` | 1 | 0.500 | 3 | `728558a9cc34f495` |
| SZ002552 | 宝鼎科技 | regime | `F1_volstate|u0.25|e0.1` | 1 | 0.500 | 2 | `2279d65d43443cde` |
| SZ300115 | 长盈精密 | regime | `F1_volstate|u0.25|e0.1` | 1 | 0.500 | 2 | `d675c9dffdd25b6b` |
| SZ300726 | 宏达电子 | structural | `gate_ratio|n150|d20|b0.0` | 2 | 0.500 | 2 | `6fec393c58ca08b1` |
| SZ300762 | 上海瀚讯 | structural | `gate_sma|n200|d10|b0.05` | 2 | 0.250 | 2 | `6ccb1c6ac0361530` |
| SZ300975 | 商络电子 | structural | `gate_sma|n250|d5|b0.05` | 1 | 0.500 | 2 | `26c79eff70976ecf` |
| SZ301021 | 英诺激光 | structural | `gate_sma|n150|d10|b0.05` | 1 | 0.500 | 2 | `ac6201721d426e0e` |
| SZ301123 | 奕东电子 | regime | `F3_chop|u0.35|e0.0` | 1 | 0.500 | 2 | `505660aeb68754b9` |
| SZ301200 | 大族数控 | structural | `donch|n100|t5.0` | 1 | 0.500 | 2 | `79cbf97b41e3087c` |

Note how many `Seg = 1` rows there are: with a single completed segment,
`null_p` cannot go below 0.500 no matter how good the rule looks. That is the
whole reason this batch should be read as "mechanically compliant" rather than
"validated".

# Part IV — A-share monitor, batch 3 (48 symbols: turnover ranks 1001-2000)
================================================================================

Batch `cn3` pushed the same pre-registered pipeline (`batch-freeze-v1`) over the
A-share universe ranked 1001-2000 by turnover. It is a fourth independent job in
this repository: it imports nothing from the other three, keeps its own watermark
file, and has its own concurrency group.

| job | file | state file | symbols | cron (UTC) |
|---|---|---|---|---:|
| US, 34 symbols | `strategy.py` / `monitor.py` | `state/state.json` | 34 | `23:00` Mon-Fri |
| A-share part II | `ashare_strategy.py` / `ashare_monitor.py` | `state/ashare_state.json` | 38 | `09:00`, `12:00` Mon-Fri |
| A-share part III | `ashare2_strategy.py` / `ashare2_monitor.py` | `state/ashare2_state.json` | 40 | `10:00`, `13:00` Mon-Fri |
| **A-share part IV** | **`ashare3_strategy.py` / `ashare3_monitor.py`** | **`state/ashare3_state.json`** | **48** | **`11:00`, `14:00` Mon-Fri** |

## ⚠️ The warning applies identically here — read it before trusting a signal
--------------------------------------------------------------------------------

* **Tier 1 = 0.** Not one of the 48 symbols qualified on a configuration that
  survived both the exact null-model test (`null_p <= 0.10`) and the boundary
  perturbation check. They are Tier 2 (40) or Tier 3 (8) picks:
  "best available", not "proven". This is now true of every batch run so far —
  five batches, 2,200+ symbols, zero Tier 1.
* **Observed 48 vs expected 41.85 by chance (ratio 1.15, z = +1.20).** The search
  evaluated 371,394 configurations; the exact null model says a pure coin-flip on
  the same segment boundaries would have thrown up ~41.85 clean symbols anyway.
  48 is what chance plus a little noise looks like.
* **The sharpest counter-argument is in the table.** Of the 48 symbols,
  **38 carry `null_p = 0.500`** — they completed exactly ONE out-of-sample
  segment and got it right. A rule with real predictive edge should show
  multi-segment symbols whose `null_p` falls well below 0.5; what is here is
  mostly single coin flips that came up heads.
* **Data and universe are aligned in this batch.** Both the ranking and every
  backtest end 2026-10-09, so unlike part III there is no "ranking uses
  information from after the test window" caveat. It did not change the verdict.

What this job is: a faithful, deterministic tracker of a frozen rule's state.
What it is not: evidence those rules predict anything.

## What is monitored
--------------------------------------------------------------------------------

1000 tickers were ranked; **878** survived data sufficiency (>= 1000 bars; 12 were
Beijing-exchange codes Tencent has no history for and 110 listed less than five
years ago). Those 878 produced **48 QUALIFIED**, and all **48 ship here** — none
of them was already watched by part II or part III.

Strategy kinds among the 48: 26 distinct configurations. "One unique strategy
per stock" is **not** what the pipeline optimises for — each symbol independently
picks the best rule for itself under `batch-freeze-v1`, and ties are allowed.

| strategy kind | symbols |
|---|---:|
| structural (`gate` / `donch` / `matrend`) | 23 |
| structure (`C1_breakout`) | 10 |
| regime (`F1_volstate` / `F3_chop`) | 9 |
| statistical (`E3_drawdown`) | 3 |
| trend (`A2_ma_slope`) | 3 |

## Verification done before it was switched on
--------------------------------------------------------------------------------

Three checks, all clean:

1. **Deployment copy vs research pipeline**, local snapshot, bar for bar —
   `48/48 identical, 0 differing bars`.
2. **SHA-256** of every frozen entry — `48/48` match `batchcn3_freeze.json`.
3. **Live Tencent pull**, aligned by date against the verified path —
   `48/48` symbols, **total differing bars 0**, **max price drift 0.000000**.
   Check 3 is the one that matters: it proves the process running in Actions —
   different IP, reverse pagination to beat the 640-row cap, recomputing from
   bar 1 — lands on the same path the out-of-sample test was run against.

The monitor tries **three Tencent endpoints**, remembering the one that last
answered: `ifzq.gtimg.cn`, `web.ifzq.gtimg.cn` and
`proxy.finance.qq.com/ifzqgtimg/appstock/app/fqkline/get`. On 2026-10-11 the WAF
began returning its 501 page for both gtimg hosts while the proxy kept serving an
identical qfqday payload (verified bar-for-bar).

## Watermarks start at 2026-10-09 on purpose
--------------------------------------------------------------------------------

Deployment happened while the **2026-10-12 session was still open**, and Tencent
serves the live intraday bar as an ordinary row. Seeding watermarks from it would
have marked 10-12 as already reported and swallowed whatever the closing bar
produced, so every watermark starts at the last completed session, 2026-10-09.
The first scheduled run replays 10-12 in full and posts its flips.

## Schedule
--------------------------------------------------------------------------------

`cron: '0 11,14 * * 1-5'` = **19:00 and 22:00 CST** (Shanghai/Shenzhen close at
15:00 CST; no DST in China). Two slots because GitHub routinely starts cron jobs
late; the second is a free retry that costs nothing. The slots are offset from the
other three jobs on purpose: each commits its own watermark back, and keeping them
apart keeps those pushes from racing (they also rebase-retry).

## Where the data comes from
--------------------------------------------------------------------------------

Tencent `fqkline`, forward-adjusted (qfq), from **2021-09-30** — the same start
date the research used. The endpoint silently caps at 640 rows and returns the
MOST RECENT 640, so the client paginates backwards until a page comes back short.
Row layout is `[date, open, close, high, low, volume]`.

Starting from 2021 rather than "the last three years" is deliberate: several state
machines use `adjust=False` EMAs whose value at bar t depends on every earlier
bar, so a truncated window drifts the whole path. Appending new bars never changes
earlier bars, so this stays exact as time passes.

## Running locally
--------------------------------------------------------------------------------

```bash
pip install -r requirements.txt
export SLACK_BOT_TOKEN=xoxb-...
export SLACK_USER=U057TNKNXPW            # or an email

python ashare3_monitor.py --status                 # what each symbol is doing now
python ashare3_monitor.py --dry-run --backfill 20  # recent transitions, post nothing
python ashare3_monitor.py --snapshot               # one summary DM, seeds watermarks
python ashare3_monitor.py                          # normal: watermark -> now
```

`ashare3_strategy.py` is generated — edit nothing in it by hand. It comes from
`src/_cn3_export_strategy.py` off `reports/batchcn3_freeze.json`; the same shared
templates produce parts II and III.

## Message format
--------------------------------------------------------------------------------

Identical shape to parts II and III:

```
🔺 *[A股] 中远海特 SH600428 — BULLISH trend STARTED*
• 标的 Symbol: *中远海特 SH600428*
• 方向 Direction: *BULLISH*（多头）
• 起始日 Start date: *2026-10-12*
• 入场价 Entry (close, 前复权): 10.95
• 模型 Model: `C1_breakout|u0.35|e0.0`
```

Because these configurations mostly slice choppily, expect a large share of
PARTIAL outcomes and short legs — that is the documented failure mode of the
research, not a bug in the monitor.

## The 48 symbols
--------------------------------------------------------------------------------

`Seg` is the number of completed out-of-sample segments; `null_p` is the exact
probability that a random sign sequence over the same segment boundaries would
also score 100% (lower = harder to explain by chance); `Tier` is the pre-registered
freeze tier.

| Symbol | Name | Family | Frozen config | Seg | null_p | Tier | SHA-256 |
|---|---|---|---|---:|---:|---:|---|
| SH600072 | 中船科技 | structural | `matrend|f50|s200|st8.0` | 1 | 0.500 | 3 | `f0af4c99a0b345fe` |
| SH600161 | 天坛生物 | structural | `gate_sma|n150|d5|b0.05` | 1 | 0.500 | 2 | `31dc34c3f9035aef` |
| SH600415 | 小商品城 | regime | `F1_volstate|u0.35|e0.0` | 1 | 0.500 | 2 | `3b9d3ae0e5618210` |
| SH600436 | 片仔癀 | structural | `gate_sma|n250|d20|b0.05` | 1 | 0.500 | 2 | `015ca490874828c6` |
| SH600726 | 华电能源 | structural | `gate_sma|n200|d10|b0.0` | 1 | 0.500 | 3 | `bd88e960ed199e05` |
| SH600758 | 辽宁能源 | structure | `C1_breakout|u0.35|e0.0` | 2 | 0.250 | 2 | `d694980659ceaa2b` |
| SH600838 | 上海九百 | structure | `C4_donchian|u0.35|e0.0` | 2 | 0.250 | 3 | `c547d36361a82b5b` |
| SH600845 | 宝信软件 | structural | `gate_sma|n250|d20|b0.05` | 1 | 0.500 | 2 | `7fe8cf9ff9fb32bf` |
| SH600885 | 宏发股份 | structural | `gate_sma|n150|d20|b0.05` | 1 | 0.500 | 3 | `76bba4a5c58c79d6` |
| SH600901 | 江苏金租 | structural | `gate_ratio|n200|d0|b0.02` | 1 | 0.500 | 2 | `fd6e48155ee94d92` |
| SH601595 | 上海电影 | regime | `F1_volstate|u0.25|e0.0` | 1 | 0.500 | 2 | `5cd76a2100089cc0` |
| SH601633 | 长城汽车 | structural | `matrend|f50|s200|st8.0` | 1 | 0.500 | 3 | `1c87130a19112bca` |
| SH603171 | 税友股份 | structure | `C1_breakout|u0.35|e0.2` | 1 | 0.500 | 2 | `8bfb7c088ff624be` |
| SH603185 | 弘元绿能 | trend | `A2_ma_slope|u0.15|e0.0` | 2 | 0.250 | 2 | `031bf4b07b9c8d5a` |
| SH603318 | 水发燃气 | structure | `C1_breakout|u0.35|e0.0` | 2 | 0.250 | 2 | `5461a8ca00a71c6b` |
| SH603669 | 灵康药业 | structure | `C1_breakout|u0.35|e0.0` | 1 | 0.500 | 2 | `8fc6b51d24977689` |
| SH603800 | 洪田股份 | regime | `F1_volstate|u0.25|e0.0` | 1 | 0.500 | 2 | `12d7e39103477158` |
| SH603890 | 春秋电子 | structural | `gate_sma|n200|d5|b0.05` | 2 | 0.250 | 2 | `2913043c1141839d` |
| SH605177 | 东亚药业 | regime | `F1_volstate|u0.25|e0.2` | 1 | 0.500 | 3 | `49abe31731219ee8` |
| SH605196 | 华通线缆 | structural | `donch|n20|t5.0` | 1 | 0.500 | 2 | `caaff8335274eb63` |
| SH688158 | 优刻得 | structural | `matrend|f20|s100|st8.0` | 2 | 0.250 | 2 | `8eebf3a047b12c15` |
| SH688375 | 国博电子 | trend | `A2_ma_slope|u0.5|e0.0` | 2 | 0.250 | 2 | `3b13f3250c155e8a` |
| SH688383 | 新益昌 | structural | `gate_ratio|n200|d0|b0.02` | 1 | 0.500 | 2 | `7664cb2b2c0561ed` |
| SZ000967 | 盈峰环境 | structural | `donch|n100|t2.0` | 1 | 0.500 | 2 | `e6162f06a6b0e8f0` |
| SZ002128 | 电投能源 | structural | `donch|n20|t5.0` | 1 | 0.500 | 2 | `65998226d01aafb0` |
| SZ002158 | 汉钟精机 | structure | `C1_breakout|u0.35|e0.1` | 1 | 0.500 | 2 | `a437524d74a860cd` |
| SZ002165 | 红 宝 丽 | structure | `C1_breakout|u0.35|e0.2` | 1 | 0.500 | 2 | `69e2db51a131b5cf` |
| SZ002180 | 奔图科技 | structural | `matrend|f50|s200|st8.0` | 1 | 0.500 | 2 | `4a5f4f13a6670978` |
| SZ002237 | 恒邦股份 | statistical | `E3_drawdown|u0.15|e0.0` | 1 | 0.500 | 2 | `dc0ed34d8c78b57d` |
| SZ002379 | 宏桥控股 | structural | `donch|n100|t5.0` | 1 | 0.500 | 2 | `fbb506fc1fd04493` |
| SZ002385 | 大北农 | structural | `matrend|f50|s200|st8.0` | 1 | 0.500 | 3 | `22e77334f7f3365e` |
| SZ002544 | 普天科技 | statistical | `E3_drawdown|u0.15|e0.0` | 2 | 0.250 | 3 | `f9ba856eaddc89e9` |
| SZ002759 | ST天际 | regime | `F3_chop|u0.35|e0.0` | 1 | 0.500 | 2 | `2ef2202aa2b84239` |
| SZ003001 | 中岩大地 | structural | `gate_ratio|n200|d0|b0.0` | 1 | 0.500 | 2 | `9369702048fae2f4` |
| SZ300001 | 特锐德 | structural | `gate_sma|n200|d0|b0.05` | 1 | 0.500 | 2 | `39cbf025e4671ce5` |
| SZ300015 | 爱尔眼科 | structural | `matrend|f20|s100|st8.0` | 1 | 0.500 | 2 | `d3ed49e66808c0b4` |
| SZ300065 | 海兰信 | structure | `C1_breakout|u0.35|e0.2` | 1 | 0.500 | 2 | `3a433138407647a7` |
| SZ300069 | 金利华电 | structure | `C1_breakout|u0.35|e0.2` | 1 | 0.500 | 2 | `9420da65e9a35c59` |
| SZ300100 | 双林股份 | regime | `F1_volstate|u0.25|e0.0` | 1 | 0.500 | 2 | `adf0fb8258f759f1` |
| SZ300102 | 乾照光电 | regime | `F1_volstate|u0.25|e0.0` | 1 | 0.500 | 2 | `b5d6775cd4bb0115` |
| SZ300137 | 先河环保 | structural | `gate_sma|n200|d0|b0.05` | 2 | 0.500 | 2 | `97797c597154dd0c` |
| SZ300257 | 开山股份 | structural | `gate_ratio|n200|d20|b0.02` | 2 | 0.250 | 2 | `a7e9c4b1dc473ed8` |
| SZ300290 | ST荣科 | regime | `F1_volstate|u0.25|e0.0` | 1 | 0.500 | 2 | `e9ef7fb70b1591cb` |
| SZ300736 | 百邦科技 | structural | `gate_ratio|n200|d0|b0.0` | 1 | 0.500 | 2 | `fbac3d334d5c6264` |
| SZ300779 | 惠城环保 | statistical | `E3_drawdown|u0.25|e0.0` | 1 | 0.500 | 2 | `e71cdbb517c0ea0d` |
| SZ300898 | 熊猫乳品 | trend | `A2_ma_slope|u0.5|e0.0` | 1 | 0.500 | 2 | `b665f212ff3ca851` |
| SZ301013 | 利和兴 | regime | `F3_chop|u0.35|e0.0` | 1 | 0.500 | 2 | `130a1b6b83531123` |
| SZ301306 | 西测测试 | structure | `C4_donchian|u0.35|e0.0` | 2 | 0.250 | 2 | `11461cfffdbe1988` |

Note how many `Seg = 1` rows there are: with a single completed segment,
`null_p` cannot go below 0.500 no matter how good the rule looks. That is the
whole reason this batch should be read as "mechanically compliant" rather than
"validated".


---

# Part V — A-share INTRADAY alert (all 126 qualified symbols)
--------------------------------------------------------------------------------

## ⚠️ This part breaks one rule by design — read it twice
--------------------------------------------------------------------------------

Parts I–IV all wait for the closing print. That is not pedantry: a daily-bar state
machine answers one question, "given completed bars, what is the state?", and its
entry/exit price *is* the close of the bar on which a leg starts or ends. That
number does not exist until 15:00 CST.

This job deliberately looks at the bar the exchange is still building. So:

**An intraday alert answers "if the session ended right now, would the strategy
print a new state?" — and nothing more.** It is not a signal, it is not confirmed,
and it can be entirely invalidated by the afternoon session. The authoritative
signal remains Part II/III/IV's post-close job. Every message says so.

Known failure mode: a state can cross at 12:30 and cross back before 15:00, so you
will occasionally see an intraday alert that the daily job never confirms. That is
expected, not a bug — it is the price of seeing anything before the close.

## What it monitors
--------------------------------------------------------------------------------

All 126 deployed A-share symbols in one job, i.e.

| batch | turnover ranks | symbols |
|---|---|---:|
| Part II | 1–500 | 38 |
| Part III | 501–1000 | 40 |
| Part IV | 1001–2000 | 48 |
| **total** | | **126** |

One run takes about **45 seconds** for all 126 (measured: 2026-10-29, 126 symbols
fetched from the GitHub-hosted runner, 44 s wall clock).

## How it decides
--------------------------------------------------------------------------------

```
history                    = daily bars from 2021-09-30 to now, from Tencent (qfq)
                             (during the session the last row is TODAY's bar,
                              still being written — call it PROVISIONAL)

base state  = build_state(history WITHOUT today's row)      completed bars
live state  = build_state(history WITH    today's row)      provisional bar

alert iff   base state != live state
```

That is exactly "today would have produced a state change". It reuses each frozen
strategy module's own `build_state`, so nothing about the strategies changed; only
the last input bar did.

Because the strategies are causal, `build_state` on the full series gives the
completed-bars answer at index `-2` for free — no second pass needed.

Each alert also carries a recomputed **invalidation level**: the price at which,
had today's whole bar sat there, the alert would not exist. It is a precise
counterfactual about a flat synthetic bar, not a forecast; the real session will
take a path the scan does not model. Read it as "how tight is this call".

## Isolation from the daily jobs
--------------------------------------------------------------------------------

This was the main design constraint. An intraday job that shares bookkeeping with a
post-close job would corrupt it (a watermark written from a partial bar silently
swallows that day's close). Therefore:

* it reads the three strategy modules but writes nothing they own;
* it has its own state file, `state/ashare_intraday_state.json`, keyed
  `symbol|date|kind|direction` so one symbol alerts at most once per day per event;
* it has its own workflow file and its own `concurrency.group`;
* verified empirically: after a real run, the only changed file on `main` was
  `state/ashare_intraday_state.json` — none of the four daily watermarks moved.

## Schedule, and why the cron looks "too early"
--------------------------------------------------------------------------------

```
cron: '30 1,3 * * 1-5'      # 01:30 and 03:30 UTC = 09:30 and 11:30 CST nominal
```

Scheduled workflows in this repository are consistently late. Measured with
`src/_gap_crondelay.py`, the single-slot US job (`cron: 0 23`) landed **+131 to
+185 minutes** late on each of the last eight weekdays. Taken literally, a
`cron: 30 4` (12:30 CST) would therefore fire between 14:30 and 17:30 CST — after
the 15:00 close — and would quietly become a second post-close job stamping
"intraday" onto final-bar readings. That is worse than no alert.

So the slots are set early, the delay lands inside the session, and the script
enforces its own guardrails:

| written where | rule |
|---|---|
| `SAMPLE_WINDOW` | alert only between **11:30 and 15:00 CST**; anything delivered after the close does nothing |
| `sleep_towards_target()` | if it arrives before 12:29 CST it waits, capped by `INTRADAY_MAX_SLEEP_MIN` (default 90) |
| message footer | every DM carries the **actual** sample time |

**Honest limitation.** The delay has a heavy tail (up to ~8h observed), so no
pure-cron scheme hits 12:30 CST with certainty. On a day when both slots land after
the close, there is simply no intraday alert — degraded, not wrong, because the
post-close jobs still cover it. If you need a guaranteed 12:30, trigger this
workflow with `workflow_dispatch` from an external cron: `dispatch` fires
immediately where `schedule` does not, and nothing in the script needs to change.

## Verification done before it was switched on
--------------------------------------------------------------------------------

The predicate was validated against reality rather than assumed. Taking the six
real transitions that occurred in 2026-10-12 .. 2026-10-19 (established earlier
with `--backfill 6`) and asking the base-vs-live comparison to reproduce them
across **all 126 symbols × 6 dates (750 checks)**:

```
predicted:  10-12 SZ002008 · 10-14 SH600726, SZ301123 · 10-15 SH605196
            10-19 SZ002552, SH603800
detected:   exactly those six
result:     MATCH — 6/6 recovered, 0 false positives
```

Then end-to-end in Actions on 2026-10-29:

* dry dispatch — 126/126 symbols fetched a live bar from the US runner, 0 alerts;
* real dispatch — 126/126 scanned, **1 alert detected and delivered** (see below);
* only `state/ashare_intraday_state.json` changed on `main`.

```
🔻 *[A股盘中预警 · 未收盘] 大族数控 SZ301200 — BEARISH trend STARTED*
• 标的 Symbol: *大族数控 SZ301200*
• 方向 Direction: *BEARISH*（空头）
• 触发日 Trigger date: *2026-10-29*（今日，未收盘）
• 触发价 Price now (前复权): 150.47
• 今日变动 vs 昨收: -4.21%
• 模型 Model: `donch|n100|t5.0`
• 失效边界 Invalidation: 反算显示今日若收在 *151.22* 及以上（现价 150.47），该信号不成立
• 采样时间 Sample: *2026-10-29 09:42 CST* · 盘中快照（未收盘）
_⚠️ 盘中未收盘，尾盘可能反复；**以收盘后每日作业的确认信号为准**。_
```

(Sampled at 09:42 because the dispatch was manual; scheduled runs land midday.)

Two things worth noticing in that example. The invalidation level is **0.5% away**
from the live price — this call is razor thin, exactly the situation the level
exists to make visible. And whether it survives to the close is unknowable at
09:42; the post-close jobs decide that.

## Running locally
--------------------------------------------------------------------------------

```bash
python ashare_intraday_alert.py                  # window enforced, posts to Slack
python ashare_intraday_alert.py --dry-run        # print the DMs, post nothing
python ashare_intraday_alert.py --status         # base vs live state per symbol
python ashare_intraday_alert.py --any-time       # ignore the window (testing only)
```

Outside 11:30–15:00 CST the script exits without alerting, so running it locally in
the evening does nothing unless you pass `--any-time`.

| variable | default | meaning |
|---|---|---|
| `SLACK_BOT_TOKEN` | — | required to post |
| `SLACK_USER` | `rayhewei@gmail.com` | `U...` id or email |
| `CN_HISTORY_START` | `2021-09-30` | must match research window exactly |
| `INTRADAY_WORKERS` | `6` | concurrent symbol fetches |
| `INTRADAY_MAX_SLEEP_MIN` | `90` | max wait towards 12:29 CST |


---

# Part VI — US intraday alert (15:00 ET)

The mirror image of Part V for the 34 qualified US symbols in `strategy.py`: one
hour before the New York close, each symbol's still-forming bar is run through its
frozen model and a Slack DM goes out if the answer differs from the one the
completed bars give. Same four parts, so skim Part V for the reasoning — what
follows is what is actually different.

## What it monitors
--------------------------------------------------------------------------------

All **34** symbols of Part I (`strategy.py`), in one job. One scan takes about
**1 second** (measured 2026-10-29 from the GitHub-hosted runner: 34 symbols, daily
series plus a 5-minute fallback where needed).

## How a "new trend" is decided
--------------------------------------------------------------------------------

Identical predicate to Part V:

```
alert iff   build_state(history WITHOUT today's bar)[-1]
              !=
            build_state(history WITH    today's bar)[-1]
```

`strategy.build_state` is imported read-only, so the emitted buy/sell logic is the
one that was frozen and tested out of sample. Only the last input bar is new.

**The one thing that is genuinely harder here** is building today's bar. Yahoo
sometimes publishes the in-progress daily row and sometimes only a null
placeholder, and unlike Tencent it gives no guarantee either way. The bar is
therefore assembled from whichever of two sources is sound:

| order | source | what it is |
|---|---|---|
| 1 | `daily-row` | today's row in the daily series, when it is already filled in |
| 2 | `5m-agg` | today's 5-minute prints aggregated: open = first print, high/low = session extremes so far, close = latest print, volume = sum |

The second source matters because these models consume **high/low**, not just a
last price — ATR, ADX and the structure blocks all read them. Using only a
spot price would silently feed every indicator a degenerate bar.

## Session-aware timing (why there is no hardcoded 15:00)
--------------------------------------------------------------------------------

The target is derived from the exchange schedule in the quote payload, not from a
constant:

```
target = regular close - 60 minutes
enter  = refuse once now >= regular close
```

So a half day (13:00 ET close) moves the sample to 12:00 ET by itself, and the
message prints the real close rather than assuming one. If the payload describes
some other session — which it does after hours and on holidays — the job falls back
to an assumed 16:00 ET close and lets the data decide whether there is a session
today: no prints today means no provisional bar means no alert.

## Isolation from the daily job
--------------------------------------------------------------------------------

Same constraint, same shape of answer:

* `strategy.py` is imported, never written;
* own state file `state/us_intraday_state.json`, keyed
  `symbol|session|kind|direction`, so one symbol alerts at most once per session
  per event no matter how many slots fire;
* own workflow, own `concurrency.group`;
* every run rebuilds the path from full history — nothing is cached, so no stored
  position can drift from the frozen strategy.

## Schedule, and why there are three slots
--------------------------------------------------------------------------------

```
cron: '0 15 * * 1-5'      # 15:00 UTC
cron: '30 16 * * 1-5'     # 16:30 UTC
cron: '0 18 * * 1-5'      # 18:00 UTC
```

Two problems compound here. The scheduler runs late (measured **+131 to +185 min**
on eight consecutive weekdays for this repo's daily US job), and cron is fixed to
UTC while New York moves off daylight saving — so the target itself slides an hour
against the schedule on the first Sunday of November:

| | regular close | target | landing window that can still sample |
|---|---|---|---|
| EDT | 20:00 UTC | 19:00 UTC | 18:30–20:00 UTC |
| EST | 21:00 UTC | 20:00 UTC | 19:30–21:00 UTC |

Each slot covers a 90-minute window of delivery delay (anything earlier than that
exits rather than sleeping, because sleeping on a runner is the expensive part —
`US_INTRADAY_MAX_SLEEP_MIN`, default 30, is the cap). Three slots cover roughly
delays of 30 to 300 minutes in both regimes:

| slot (UTC) | EDT covers | EST covers |
|---|---|---|
| 15:00 | 180–300 min | 270–360 min |
| 16:30 | 120–210 min | 180–270 min |
| 18:00 | 30–120 min | 90–180 min |

Anything that lands after the close refuses to sample and exits in seconds. Every
message states the time it was actually sampled. Same honest limitation as Part V:
the delay has a heavy tail, so a day exists where all three slots miss and there is
no intraday alert — degraded, not wrong, because the post-close job still covers
it. A guaranteed 15:00 ET needs `workflow_dispatch` from an external cron.

## Verification done before it was switched on
--------------------------------------------------------------------------------

**1. The predicate, against real history.** `src/_us_intraday_test.py` replays the
last 150 sessions of every one of the 34 symbols, treating each finished session in
turn as if it were today, and compares what the predicate says against what the
strategy actually did:

```
checks: 5100   true alerts 13   false positives 0   missed 0   quiet 5087
```

Every real transition was caught; nothing else fired. As a second signal the test
reports, for each flagged session, how far the close would have had to move for the
alert to vanish — from 0.05% (noise-thin) to more than 3% (solid). That spread is
why every alert carries its own invalidation level.

**2. The data plumbing, from the runner.** Yahoo answers this workstation with
403, so it was probed where it will actually be used. Findings on 2026-10-28, a
completed session:

* the daily series does contain that session's row, complete;
* reconstructing the same session from its 5-minute prints reproduces it — with
  **max relative difference 1.5e-3 to 4.4e-3** across symbols when cross-checked
  against already-finalised sessions. Small, but not zero: the intraday tape misses
  some off-exchange prints, so a `5m-agg` high/low can sit slightly inside the
  official range. Worth knowing, immaterial next to how far these models move
  before they flip (see the stability figures above), and it only applies to the
  fallback route.

**3. End-to-end.** A dry dispatch walked all 34 symbols: session resolved from the
exchange schedule to 16:00 ET, target 15:00 ET, 33 with a live bar, 1 explained
skip (below), 0 alerts — which was correct, since the last completed session had no
transitions.

**4. The messages themselves**, rendered offline for both shapes and both edge
cases (`src/_us_render_test.py`), including the two failures that are easy to get
wrong: no invalidation level found, and no previous close known.

```
🔻 *[US intraday alert · UNCONFIRMED] NVDA — BEARISH trend STARTED*
• Symbol: *NVDA*
• Direction: *BEARISH*
• Session: *2026-10-29* (still trading)
• Price now: 150.47
• Move vs last confirmed close: -4.21%
• Model: `gate_ratio|n200|d0|b0.02`
• Invalidation: recomputing today at *151.22* or above (now 150.47) makes this alert disappear
• Sampled: *2026-10-29 15:00 ET* — regular close 16:00 ET, target 60 min before it
_⚠️ Sampled before the close — the last hour can flip it back. **The post-close job remains authoritative.**_
```

Not yet exercised on live data: whether Yahoo publishes today's *daily* row during
the session (the 5-minute route covers it if not, which is why it exists), and a
real Slack delivery from this specific job — though the Slack helpers are the same
ones the A-share job delivered through on 2026-10-29, with the same secrets.

## Known symbol-level issue: ATYR
--------------------------------------------------------------------------------

During verification Yahoo began answering **ATYR with two bars** — the stock
trades near $0.13 after a long decline, and looks to be on its way off the
exchange. Consequences and actions:

* the daily job was scoring those two bars and advancing ATYR's watermark, which
  reports nothing real and quietly discards whatever printed around the outage;
* both jobs now require **≥ 250 bars** (the slow gates look back 200–250) and
  otherwise ignore the fetch, leaving the watermark untouched. Nothing changed for
  the other 33 symbols — while a history is intact the emitted signals are exactly
  what they were;
* ATYR will therefore produce no alerts until its history is real again. That is
  deliberate: an alert computed from two bars is worse than no alert.

## Running locally
--------------------------------------------------------------------------------

```bash
python us_intraday_alert.py                       # window enforced, posts to Slack
python us_intraday_alert.py --dry-run             # print the DMs, post nothing
python us_intraday_alert.py --status              # base vs live state per symbol
python us_intraday_alert.py --probe               # show how today's bar is built
python us_intraday_alert.py --any-time            # ignore the window (testing)
```

Outside the session the script exits without alerting, so running it on a closed
market does nothing unless you pass `--any-time`.

| variable | default | meaning |
|---|---|---|
| `SLACK_BOT_TOKEN` | — | required to post |
| `SLACK_USER` | `rayhewei@gmail.com` | `U...` id or email |
| `US_INTRADAY_WORKERS` | `6` | concurrent symbol fetches |
| `US_INTRADAY_MAX_SLEEP_MIN` | `30` | max wait towards the target |
| `US_INTRADAY_LEAD_MIN` | `60` | minutes before the close to sample at |
| `US_INTRADAY_MIN_BARS` | `250` | refuse to score a shorter history |


--------------------------------------------------------------------------------
# Part VII — The ONE-MONTH book (11 symbols)

Parts I-III monitor 34 US symbols selected against the **original** ground truth:
a 15% move at any time. Under a stricter ground truth — a 15% move only counts if
it is reachable within **21 trading bars** of the leg's start (one month) — a
different and much smaller set survives the same pre-registered protocol. That
set is deployed here as a separate book.

| book | selection | symbols | files |
|---|---|---|---|
| anytime 15% | `batch-freeze-v1` | 34 | `strategy.py`, `monitor.py`, `state/state.json` |
| one-month 15% | `mx-freeze-v1` (horizon 21) | 11 | `us_month_strategy.py`, `us_month_monitor.py`, `state/us_month_state.json` |

The 11: `ASTS BUD FCX GEO GNRC HL LCID LRCX LUMN MU TWLO`.

## Why a separate job instead of adding 11 rows to strategy.py

The two books answer different questions, and the horizon lives in the *scoring*
layer (which ZigZag legs are ground truth, and the exact null model), not in the
state machine. Putting them in one file would mean one watermark, one Slack
message template, and no way to tell a reader which criterion a signal belongs
to. Separate files make the confusion impossible; the cost is ~200 lines of
duplicated primitives, which is cheaper than a mislabelled alert.

## What is and is not shared with Part I-III

Shared, byte for byte: the feature blocks, the state machines, `rule_score`,
`state_from_score`, and the state semantics (`+1` BULLISH, `-1` BEARISH, `0`
NEUTRAL, computed causally from closes only). Verified per bar against
`src/features.py`, `src/models.py` and `src/gate.py` — see
`src/_usm_emit.py`, which also refuses to run if any config, tier or SHA-256 in
`us_month_strategy.py` differs from the freeze records
(`reports/batchmy_freeze.json`, `reports/batchmz_freeze.json`).

Different: the label attached to a finished leg (below), the Slack template, the
watermark, the workflow, the concurrency group, the schedule slot.

## How a leg is judged

Label is decided by the **best close inside the first 21 bars**, not by where the
position eventually exited:

| label | meaning |
|---|---|
| SUCCESS | a ±15% move happened within 21 bars, in the trade's direction |
| FAILURE | a ±15% move happened within 21 bars, against the trade |
| PARTIAL | no ±15% move inside 21 bars — the model held, the move did not come |

A leg that made 30% over 60 bars is PARTIAL here. That is the point of the book:
it reports whether a *monthly* trend appeared, not whether the position ended in
the money. The END message therefore shows both numbers — the trade at exit and
the one-month test — so the two can never be read as the same thing.

## Slack message

Every message carries the criterion explicitly, in the header and in its own
line, so it can never be mistaken for an anytime-15% alert:

```
🔺 *BUD — BULLISH trend STARTED*  _ONE-MONTH BOOK · one-month 15%_
• Symbol: *BUD*
• Direction: *BULLISH*
• Start date: *2026-01-12*
• Entry price (close): 66.74
• Watch: ±15% within *21 trading bars* of the start bar
• Criterion: *15% price change within one month* (21 trading bars) — NOT the anytime-15% book
• Model: `donch|n20|t5.0` · tier 2 · mx-freeze-v1
```

## Schedule

`30 0 * * 2-6` UTC = 20:30 ET Mon-Fri (EDT) / 19:30 ET (EST), always after the
16:00 ET close and offset from `trend-monitor`'s 23:00 UTC slot so the two jobs
do not contend for the same rebase window. Measured cron delay in this repository
is +2-3 h, which lands the run at ~02:30-04:00 UTC — still the same New York
evening.

`state/us_month_state.json` ships with an empty watermark map on purpose: a
symbol with no watermark reports nothing on its first run and only records the
latest bar, so switching the job on does not replay five weeks of history into
Slack. Use `workflow_dispatch` with `backfill=60` to preview on purpose.

## Running locally

```bash
python us_month_monitor.py                 # normal run
python us_month_monitor.py --dry-run       # print the DMs, post nothing
python us_month_monitor.py --backfill 60   # report the last 60 bars
python us_month_monitor.py --status        # current state per symbol
```

# Part VIII — The A-share ONE-MONTH book (58 symbols)

Parts II–IV monitor 126 A-share symbols selected against the **original** ground
truth: a 15% move at any time. Under the stricter ground truth — a 15% move only
counts if it is reachable within **21 trading bars** of the leg's start (one
month) — the 1,660-name union (cn + cn2 + cn3) re-screened to **58** names
(batch `cnb`, the same screen re-run with the earnings blackout — see Part IX).
They are deployed here as a fourth, separate A-share book.

| book | selection | symbols | files |
|---|---|---|---|
| anytime 15%, 1–500 | `batch-freeze-v1` | 38 | `ashare_strategy.py`, `ashare_monitor.py`, `state/ashare_state.json` |
| anytime 15%, 501–1000 | `batch-freeze-v1` | 40 | `ashare2_strategy.py`, `ashare2_monitor.py`, `state/ashare2_state.json` |
| anytime 15%, 1001–2000 | `batch-freeze-v1` | 48 | `ashare3_strategy.py`, `ashare3_monitor.py`, `state/ashare3_state.json` |
| **one-month 15%** | **`mx-freeze-v1` (horizon 21)** | **58** | **`ashare_month_strategy.py`, `ashare_month_monitor.py`, `state/ashare_month_state.json`** |

The 58 (batch `cnb`, `reports/ASHARE_MONTH_QUALIFIED_cnb.csv`; batch `cnm`,
`reports/ASHARE_MONTH_QUALIFIED_cnm.csv`, is the same list without SH603618):

```
SH600103 SH600157 SH600183 SH600219 SH600360 SH600362 SH600415 SH600613 SH600838
SH601218 SH601225 SH601595 SH603032 SH603171 SH603318 SH603353 SH603618 SH603667
SH603669 SH603990 SH688012 SH688020 SH688068 SH688090 SH688202 SH688256 SH688262
SH688308 SH688368 SH688375 SZ000967 SZ001212 SZ001267 SZ002115 SZ002158 SZ002165
SZ002465 SZ002703 SZ002730 SZ002759 SZ002787 SZ002792 SZ300042 SZ300065 SZ300069
SZ300163 SZ300244 SZ300274 SZ300475 SZ300570 SZ300759 SZ300927 SZ300936 SZ301013
SZ301123 SZ301128 SZ301306 SZ301321
```

Note this is a *different* set from the 126 names watched by Parts II–IV: 31 of
the 58 also qualified under the old criterion, 27 are new, and most of the old
126 are not here. Nothing is de-duplicated across books on purpose — a symbol can
be in both if it passed both criteria, and the two messages carry different
criteria so they cannot be confused.

## Why a separate job instead of adding 58 rows to ashare3_strategy.py

The horizon lives in the **scoring** layer (which ZigZag legs are ground truth,
and the exact null model), not in the state machine. Sharing a module would mean
sharing a watermark and a Slack template, and no way to tell a reader which
criterion a signal belongs to. The cost is ~600 lines of duplicated primitives,
which is cheaper than a mislabelled alert.

## How a leg is judged

Label is decided by the **best close inside the first 21 bars**, not by where the
position eventually exited:

| label | meaning |
|---|---|
| SUCCESS | a 15% move happened within 21 bars, in the trade's direction |
| FAILURE | a 15% move happened within 21 bars, against the trade |
| PARTIAL | no 15% move inside 21 bars — the model held, the move did not come |

A leg that made 30% over 60 bars is PARTIAL here. That is the point of the book:
it reports whether a *monthly* trend appeared, not whether the position ended in
the money. The END message therefore shows both numbers — the trade at exit and
the one-month test — so the two can never be read as the same thing. (Some
`gate_*` configs hold a position for hundreds of bars; the END message then
reports the 21-bar verdict for a leg that lasted far longer. That is the label
the criterion defines, not a claim about the trade.)

## Slack message

Every message carries the criterion in the header and on its own line, in both
languages, so it can never be mistaken for an anytime-15% alert:

```
🔺 *[A股] 翰博高新 SZ301321 — BULLISH 趋势启动 STARTED*  _A股·一个月 A-SHARE ONE-MONTH · 一个月内 15%_
• 标的 Symbol: *翰博高新 SZ301321*
• 方向 Direction: *BULLISH*（多头）
• 起始日 Start date: *2026-08-04*
• 入场价 Entry (close, 前复权): 32.95
• 观察 Watch: ±15% within *21 trading bars* of the start bar
• 口径 Criterion: *一个月内 15% 价格变动 / 15% price change within one month*（21 个交易日 / 21 trading bars）— 不是不限时间的 15% / NOT the anytime-15% book
• 模型 Model: `B4_expansion|u0.35|e0.0` · tier 3 · mx-freeze-v1
```

An END message replaces the last-but-two line with the one-month verdict, e.g.
`峰值 +15.9%，出现在窗口第 4 根 (≤21) → 一个月内 15% 成立 / YES`, or
`21 根内没有 ±15%（最佳 +9.4%）→ 不构成月级趋势 / did not qualify`.

## Schedule

`0 16` and `0 19 * * 1-5` UTC. Shanghai/Shenzhen close at 15:00 CST = 07:00 UTC
and China has no DST, so both slots are hours after the bar is final; with the
measured +2–3 h cron delay in this repository they land ~18:00–19:00 and
~21:00–22:00 UTC. Both are offset from every other job here (US 23:00, US
intraday 15:00/16:30/18:00, A-share 01:30/03:30/09:00–14:00 UTC) so the
commit-back steps do not contend for the same rebase window. The second slot is
a free retry; with a watermark already at today's bar it finds nothing new and
posts nothing.

`state/ashare_month_state.json` ships with an empty watermark map on purpose: a
symbol with no watermark reports nothing on its first run and only records the
latest bar, so switching the job on does not replay months of history into
Slack. Use `workflow_dispatch` with `backfill=60` to preview on purpose.

## Verification done before it was switched on

1. **Records** — `src/_cnm_emit.py` refuses to proceed unless every config,
   tier and SHA-256 in `ashare_month_strategy.py` equals
   `reports/batchcnm_freeze.json`, and the module carries `HORIZON = 21` /
   `MOVE_THRESHOLD = 0.15`.
2. **Parity, research harness** — for all 57 symbols the deployed
   `build_state()` equals `batch_freeze.rebuild_state()` **bar for bar** on the
   local snapshots (57/57 OK, 1,001–1,214 bars each).
3. **Parity, live feed** — `src/_cnm_live_check.py` fetches the live Tencent
   series exactly as the monitor does and compares the overlap with the
   snapshot. **55/57 identical.** Two differ, both by the documented qfq
   re-base (a dividend rescales the historical prefix, so the ratios that
   straddle the ex-date move):
   `SH600219` 1 bar (2023-05-22, +1 vs −1 flicker) and `SH600415` a contiguous
   32-bar block (2026-07-09 → 08-2x, live NEUTRAL vs snapshot BEARISH). Both
   paths agree again after the block, and both agree on the last bar. This is a
   data-vintage property of forward-adjusted prices, identical for the three
   other A-share jobs; it is not a code difference. Because the job never
   replays bars older than its watermark, it starts clean.

## Running locally

```bash
python ashare_month_monitor.py                  # normal run
python ashare_month_monitor.py --dry-run        # print the DMs, post nothing
python ashare_month_monitor.py --backfill 60    # report the last 60 bars
python ashare_month_monitor.py --snapshot       # one summary DM, then seed watermarks
python ashare_month_monitor.py --status         # current state per symbol
python ../src/_cnm_emit.py                      # records + parity check
python ../src/_cnm_live_check.py                # live feed vs snapshot
```


---

# Part IX — Earnings blackout (all six books)

No book opens a position on the bar that prices an earnings release; the next
bar is allowed again. An existing position is **not** force-closed, and a 15%
move that spans a release still counts.

| | |
|---|---|
| Rule | blocked bar = first trading bar strictly after the release date (both markets publish after the close) |
| Entry | deferred exactly one bar; a would-be flip holds the old side one more bar |
| Truth / scoring | untouched — a release date never changes the ground truth |
| Switch | `EARN_BLACKOUT=0` restores the frozen behaviour exactly |
| Code | `earnings.py` (deployment) ≡ `src/earn_blackout.py` (research) |

## Which books enforce it

| book | file | blackout |
|---|---|---|
| US one-month (11) | `us_month_monitor.py` | yes |
| A-share one-month (58) | `ashare_month_monitor.py` | yes |
| US anytime 15% (34) | `monitor.py` | yes |
| A-share anytime 15% (38/40/48) | `ashare_monitor.py` / `ashare2_monitor.py` / `ashare3_monitor.py` | yes |
| the two intraday alerts | `us_intraday_alert.py`, `ashare_intraday_alert.py` | no — they only report transitions of the anytime books on the current bar |

Each monitor takes `--earn-days N` (A-share default 30, US default 400 and
ignored beyond the feed's four quarters). The feed is fetched once per run;
if it fails the run continues **without** the blackout and says so in the log —
it never silently changes the book.

## Feeds, and how far back they reach

| market | source | coverage | per run |
|---|---|---|---|
| A-share | eastmoney `RPT_PUBLIC_BS_APPOIN`, batched by appointment-date window | 17–24 quarters per symbol, 1,660/1,660 | 1–9 requests |
| US | Nasdaq `api/company/<sym>/earnings-surprise` | **last 4 quarters only** | 1 request per symbol |

The US date-first calendar endpoint reaches 2021 but answers in 30–45 s per
calendar date and rate-limits hard, so it is not usable in a daily job. The
consequence is stated wherever it matters: the US blackout can only bind inside
the last ~12 months, the A-share one covers the whole history.

## Not blocked, by decision

A-share **业绩预告** (pre-announcements) are **not** blocked — they arrive 2–8
weeks before the report and are frequently intraday surprises. The rule covers
the scheduled disclosure date only. Blocking pre-announcements would need a
separate causal feed and a separate pre-registered batch; it was explicitly
dropped on 2026-11-13 rather than half-implemented.

## Re-frozen under the rule (2026-11-13)

The books below were originally selected **without** the rule, so they were
re-selected with it — new pre-registration, new search, one OOS read.

| batch | judge | universe | qualified | E | ratio | vs the old book |
|---|---|---:|---:|---:|---:|---|
| `cnb` | mx (H=21), same as `cnm` | 1,660 A-share | **58** | 47.95 | 1.21 | 57 → 58, added SH603618; no qualified symbol changed config |
| `nge` | mx (H=21), same as `mx/my/mz/me` | 526 US | **11** | 10.90 | 1.01 | identical set, so the US book is unchanged |

Batch `ng` was **not** re-run: it used a different (direction-race) judge whose
source was lost on 2026-11-06, and the reconstruction from its archived rows
does not reproduce it exactly. It is not reused for any frozen batch.

Tier 1 is empty in both — the twelfth consecutive batch. Neither ratio is
distinguishable from chance (P = 0.087 and 0.528); the rule changed *which*
names qualify, not whether the screen works.

Reports: `reports/ASHARE_MONTH_TREND_CNB_2026-11-13.md`,
`reports/US_MONTH_TREND_NGE_2026-11-13.md`, exposure measurement in
`reports/EARNINGS_BLACKOUT_FEASIBILITY_2026-11-13.md`.

## Verification actually run

| check | result |
|---|---|
| blackout off reproduces the archive | A-share `cnm` 1,233 rows × 23 cols identical; US `mx` 1,233 rows × 23 cols identical |
| A-share module records vs `cnb` freeze | 58/58 configs, tiers, SHA-256 — 0 problems |
| A-share module vs research state path | 0 failures / 58, bar by bar |
| deployment path vs tested path (`build_state` + blackout vs `mx_freeze.rebuild_state`) | 0 failures / 58 |
| US deployed 11 vs `nge` freeze | same 11 symbols |

## Local use

```bash
python earnings.py --market cn --days 12      # what the blackout would block today
EARN_BLACKOUT=0 python ashare_month_monitor.py --dry-run --backfill 60
python ashare_month_monitor.py --status --earn-days 250   # wide window for review
```
