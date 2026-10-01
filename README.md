# stock-signal-workbuddy — bullish / bearish alerts via Slack DM

Daily GitHub Actions job that watches the 34 symbols whose frozen strategies
qualified on the out-of-sample test, and sends you a **Slack direct message** the
moment a bullish or bearish trend **starts** or **ends**.

---

## ⚠️ Read this before you rely on it

The 34 symbols below qualified *mechanically* on the untouched OOS test, but the
batch-wide audits say this is what coin-flipping looks like:

| batch | symbols | searched configs | VAL-clean obs / expected | OOS qualifiers | OOS obs / expected by chance |
|---|---:|---:|---:|---:|---:|
| 1 | 5 | — | — | 0 | — |
| 2 | 45 | 19,035 | 441 / 474.15 = **0.93** | 5 | 5 / 4.95 = **1.01** |
| 3 | 405 | 171,315 | 5,073 / 5,242.44 = **0.97** | 29 | 29 / 29.53 = **0.98** |

Batch 3 qualified 29 symbols where 29.53 would be expected from random signs —
i.e. **fewer than chance**. Most of these strategies make only **one or two**
directional calls over a five-year window, and their exact null probability is
0.50 (one call, right direction = coin flip) or 0.25 (two).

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
