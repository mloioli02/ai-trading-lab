# Phase 5 · paper research desk

[Results and data-source audit](phase5-results.md) · [Rulebook](../AGENTS.md) · [Benchmark rules](continuous.md) · [Private server setup](cloud.md)

## Quick start

On macOS or Linux with Python 3.11+ and SQLite, run from the repository root. No external Python packages, AI subscription, exchange login or wallet are required.

```sh
python3 -m trading_lab.liquid --once && python3 -m trading_lab.desk
```

The first command records top-of-book observations. The second downloads the frozen study history on first use, registers candidates, evaluates them, saves yesterday's UTC brief and prints a current partial-day preview. An absent benchmark database appears as unavailable. A new machine has no prior trading history. For an existing live database add `--benchmark /path/to/live.sqlite3`. Use `--offline` on the desk command to prevent downloads.

For continuous local use, run these in three terminals from the same checkout. Keep the computer awake. The original `python3 -m trading_lab.live` command still works by itself.

```sh
LAB_BRIEFS=runs/desk/briefs python3 -m trading_lab.live
python3 -m trading_lab.liquid
python3 -m trading_lab.desk --daemon
```

Open [the local dashboard](http://127.0.0.1:8765). The latest completed brief is also in `runs/desk/briefs/latest.txt`. The lead reviews the previous UTC day at 00:05 UTC and catches up missed days on restart. It processes at most one saved brief per day. The first boot starts with the most recently completed review period. Availability gaps stay visible. Research verdicts are cumulative as of review time. No email, background service or system scheduler is installed by a local run.

## What the agents do

These are specialized Python workers. The research agent fits a small statistical learning model locally. The independent verification agent uses separate code to recompute the evidence. The lead orchestrates them and a deterministic reporting worker. They have no model-generated code, tool permissions or execution callbacks. There are no hosted chat agents. The coordinator is a single scheduled process to conserve memory. Its Docker service sees the paper databases through read-only mounts, cannot see the host approval directory and cannot write execution code. The isolated liquid process reads only operator releases. Use Docker for these filesystem boundaries. Anyone editing the source or controlling the host is trusted.

The research hypothesis is persistence or reversal of recent returns. Prior research on [cryptocurrency momentum](https://www.nber.org/papers/w24877) and [time-series momentum](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2089463) motivates testing. It supplies no proof about these assets, parameters or dates.

1. Download completed daily USD OHLCV in chunks of 250 days from a single venue. Check timestamp boundaries, expected calendar, strict order, duplicates, positive finite values, high/low consistency and SHA-256 digests. Missing data aborts the affected collection. The files are private under `runs/desk/history/SYMBOL/`. A matching digest establishes snapshot integrity relative to that manifest. It cannot detect incorrect upstream prices.
2. Freeze development from 2022-01-01 through 2024-12-31. Hold 2025 separately. At the open of day t, the signal uses the return from the close of t−2−L to t−2. The target for training is the open-to-open return from t to t+1. Fit a zero-intercept ridge coefficient `sum(x*y)/(1+sum(x*x))` on the first 548 crypto days. Test L = 7 and 28 sessions. Positive slopes select momentum and negative slopes select reversal. Hold long only when the signed return is positive, otherwise target cash. The horizon and direction are frozen. No shorts or leverage.
3. Verification independently checks the formula, fitting cutoff, horizon, lag, venue, observed calendar and sample size. The fixed universe contains surviving liquid coins and has selection bias. No conclusion about all crypto or delisted assets follows. Annual boundaries and parameters were chosen for this experiment. There is no independent point-in-time universe database.
4. Run three disjoint forward blocks with expanding available history. The coefficient stays frozen. Reset to $100 at each block, liquidate on the final open when feasible. Require at least two positive blocks, positive sum of block returns, no blocked or stranded positions and no verification objections before final evaluation. One sealed registration per symbol prevents reuse. An interrupted seal fails closed. The desk never replaces a rejected version or optimizes against validation. Future versions need a new preregistered protocol and unused data.
5. Evaluate qualified rules once on 2025. Model 60 bps per side ([Coinbase fee schedule](https://help.coinbase.com/en/exchange/trading-and-funding/exchange-fees)), 10 bps adverse slippage, and 0.01% of prior daily USD turnover as capacity before a further 50% haircut. Stress triples slippage and divides capacity by ten. Historical OHLCV cannot establish actual available depth, spreads, latency or execution at an opening price. This is a daily proxy model. Its opening risk check sees the opening mark. The live simulator uses subsequent observed books.
6. Require positive net returns under both cost scenarios, sufficient closes and no liquidity failures. Test the one-sided mean of daily net portfolio returns against cash with 4,999 deterministic centered circular block resamples. Nonpositive returns, constant series or fewer than ten blocks get p = 1. Use the worse p-value and multiply by `4 × j × (j+1)` capped at one, where j is the permanent family number. This reserves four choices per market and spends a summable 5% family-wise budget. Require adjusted p ≤ 0.05. This is an approximate dependence-aware screen with limited power. It does not prove risk-adjusted alpha or superiority to buying and holding.

| Market | Training / minimum forward / minimum validation sessions | Horizons | Minimum closes | Block length |
|---|---|---|---|---|
| Crypto | 548 / 500 / 365 | 7, 28 | 12 | 14 |
| US stocks | 378 / 350 / 245 | 5, 20 | 10 | 10 |
| US ETFs | 378 / 350 / 245 | 5, 20 | 8 | 10 |

US securities require user-supplied adjusted OHLCV, an independent exchange session calendar for 2022–2025, and a credential-free HTTPS provenance URL. Run `python3 -m trading_lab.datasets --help`. Use CSV header `date,open,high,low,close,volume` in ascending order, and a calendar with one ISO date per line. Choose `stock` or `etf`. Research models assume 5 bps fees and 10 bps stock or 5 bps ETF slippage per side. Only development diagnostics run. Corporate actions, delistings and historical membership cannot currently be independently certified, so equity validation and activation are blocked.

## Risk, permissions and reporting

- The original memecoin portfolios retain their rules. The common operator stop freezes new paper observations and fills. Prices can become stale while paused. Pending orders remain subject to the original expiry rules after resumption.
- Each approved liquid version has its own $100 paper account under `runs/liquid/paper.sqlite3`, with no cash sharing. Target 8%, maximum exposure 10%, daily equity loss threshold 2% from the previous observed closing balance. Exposure or loss breaches queue a risk exit and halt entries for the UTC day. Thresholds cannot guarantee realized loss limits. A missing quote or insufficient size can delay an exit. The wall requires a verified book no older than 15 seconds, spread ≤ 0.5%, and twice the order value in displayed size. There is no averaging down. Decisions queue for a later book at least two seconds after the signal. Entries expire after 180 seconds. Sells retry. The paper book uses ask for buys, bid for sells, 10 bps extra slippage and 60 bps fees.
- **Emergency stop** from the repo root on the server with `sudo touch controls/STOP`. For a local run use `mkdir -p controls && touch controls/STOP`. To resume deliberately, rename that file with `sudo mv controls/STOP controls/STOP.saved` (omit sudo locally). Never place this control inside an agent-writable folder. An unmounted configured directory blocks execution.
- Run `python3 -m trading_lab.registry` to see trial IDs and reasons (on the host use `sudo python3 -m trading_lab.registry --root desk-state`). The evidence stays in `runs/desk/registry.sqlite3` locally. SQLite triggers prevent ordinary updates and deletes. This is an append-only application log, not tamper-proof storage against a host administrator. Back it up with the frozen history. Never reset it to obtain another test.
- **No automatic promotion.** Only after reviewing an accepted trial and independently confirming its assumptions, the human operator can run `python3 -m trading_lab.operator FULL_TRIAL_ID` on the host. The tool requires an exact interactive confirmation and reproduces the frozen verification and scores. It creates a new immutable-by-convention version file and refuses to overwrite one. The current interpreter supports version 1 only. Its allowlist excludes risk settings. On the server use `sudo python3 -m trading_lab.operator FULL_TRIAL_ID --root desk-state`. No trial from this run qualifies.
- Night shift checks failures, losses, rejection follow-ups and risk events. Research repeats a daily $8 spread and stressed-depth diagnostic on observed books. Verification independently checks those counts through the risk wall. The brief contains at most three evidence-backed suggestions. They are never applied. New ideas require new development evidence, an independent validation window and human approval. Book samples expire after 30 days. Account history and decisions persist.

## Costs and tests

The run environment exposed interactive Codex models but had no deployment API key or local LLM server. API access cannot be inferred from a chat subscription. No AI endpoint was called by the desk. Python's timed UTC loop and persisted reports work without cron. No external scheduler or paid alert service is configured.

| Monthly item | Expected cost |
|---|---|
| Infrastructure | $0 incremental on an existing machine, excluding electricity. [DigitalOcean](https://www.digitalocean.com/pricing/droplets) lists $4 for 512 MiB and $6 for 1 GiB. Three containers have not been load-tested on 512 MiB. Allow for tax, storage, backups and traffic. |
| Market data | $0 with the implemented public endpoints. No paid fallback. Access, terms and limits can change. |
| AI inference | $0 with the local regression and deterministic agents. For comparison only, [GPT-5 mini](https://developers.openai.com/api/docs/models/gpt-5-mini) lists $0.25 per million input tokens and $2 per million output tokens. At 30,000 input and 3,000 output tokens daily for 30 days that would be about $0.41, excluding tools. It is neither enabled nor required. |

Run `python3 -m unittest discover -q` for offline tests. Run `python3 -m trading_lab.probe` for a bounded three-round network check. For integration tests use the recorded private history and at least two book samples, then run `python3 -m unittest tests.verify_private -v`. The integration suite reads development data only. Its temporary simulator cannot touch the active database. Do not publish raw market data, private reports or operator files.
