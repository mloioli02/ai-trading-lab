# Phase 6 checkpoint log

[Executive summary and deployment evidence](../reports/production.md) · [Private cloud setup](cloud.md) · [Reproduce the study](#reproduce-historical-research-on-a-mac)

## A · Deployment boundaries

Audited all tracked Phase 5 files and the reference tree at bef5ec8. Original suites passed (90 offline plus three private). The original Docker desk ran historical training, the primary backup missed liquid and research state, and the two secondary services lacked health checks. The cloud desk now runs reporting only. Dedicated host timer snapshots three locked databases via SQLite online backup, validates integrity, includes history and reports and keeps three sets. Recovery checks hashes before changing files and retains a rollback copy. Secure controls and passwords stay outside backups. The CI script uses a disposable public GitHub runner and ephemeral secrets. Only the operator's actual tailnet can verify private connectivity.

## B · Historical inputs

All 144 monthly [Binance archive](https://github.com/binance/binance-public-data) files matched published SHA-256 checksums. The local raw cache and normalized files are write-once. The detailed local quality.json retains all URLs and source digests. [Portable quality summary](../reports/data-quality.json) lists normalized hashes. A partial zero-trade candle and a missing hour on March 24, 2023 leave 12:00 and 13:00 UTC unavailable for all symbols. Each has 35,062 complete hourly observations. No interpolation. Rolling features require contiguous history. Prices are USDT. The archive is separate from Phase 5 USD studies. Benchmark returns are research references, with fees and adverse execution applied on both sides. The matched line is a fractional investment in the reference path plus cash.

Published fee schedules checked December 17, 2026 UTC. [Binance regular spot](https://www.binance.com/en/fee/trading) maker/taker 10/10 bps without discounts, [Coinbase Exchange $0–10k](https://help.coinbase.com/en/exchange/trading-and-funding/exchange-fees) 40/60 bps, [Kraken Pro Tier 1](https://support.kraken.com/articles/cross-platform-fee-tier-changes) 40/80 bps. The historical model uses a flat Binance taker assumption across the sample, 2 bps half-spread, 5 bps slippage, 5 USDT minimum and 0.005% of prior hour quote volume as a capacity proxy. Historical instrument filters, actual fees, sizes and spreads are unknown. No venue substitution.

## C · Preregistration and historical evaluation

Freeze 92 deterministic and reserve 66 predictive configurations. The first run writes a private immutable manifest with code and input hashes, version and timestamp before evaluation. R01–R21 refer to the supplied DOI order. Chronological outer years 2023–25 use expanding histories with a 747-hour gap. Two earlier, purged inner intervals provide diagnostics, with no deterministic retuning. All prior data are historical evaluation. No Phase 5 validation file is read. Undefined indicators block entry. Last observed marks are carried for accounting only. Blocked exits retry. No intrabar stops are assumed. Missing observations invalidate rolling windows. A 720-hour truncated exponential average bounds leakage. The secondary relative-strength variant requires all three weekly returns positive.

Charge the entire finite grid, including failures. Apply Holm separately within deterministic and predictive blocks, with each block receiving its number of slots divided by 158 of the familywise 5% budget. Use the worst of three paired daily block-bootstrap p-values. Eight-block combinatorial PBO and daily deflated Sharpe are diagnostics. Report daily mean confidence intervals, nominal full and exposure-matched passive references and net returns on deployed amounts. Shadow eligibility requires 50 closes, positive expectancy and compound return, positive performance in at least two outer years, no year over 75% of positive annual sums, positive aggregate return under each stress, no stranded exit, matched benchmark superiority and adjusted significance. All symbols are prespecified asset-specific tests. Never tune by inspecting outer outcomes.

## D · Probabilities

The three logistic regularization settings use alpha = 1/C in the pinned implementation. Each outer window has two expanding inner windows for selection by mean calibrated log loss. Within each training prefix a further embargo separates the initial fit from the final 22% reserved for Platt calibration. Scaling uses only initial fit observations. Predictions require sufficient effective class counts and estimated net EV above twice its approximate horizon-adjusted standard error. Positive and below-buffer returns retain their actual signs. These bands are estimates, not a guarantee of coverage. Store predictions privately with decisions and realized targets. No historical book feature is invented. Run both baseline and challenger on the frozen grid, with an additional stability and incremental return hurdle for the challenger.

## E · Prospective observation

The original three accounts retain signal and execution rules. The field study keeps the discovery cohort, attempts, available provider fields and the first control decision per mint, including rejection. At 5/15/30 minutes a strictly new timestamped quote is required within a two-minute tolerance. Up to two additional passive checks run after normal selections without passing those quotes to portfolios. An $8 gross reference quantity tests sell capacity after costs. Proceeds below $6.40 count as substantial loss. Stranded means an observed capacity failure while a control exit is pending, not a claim of permanent illiquidity. Missing depth is unknown. Quote gaps, provider outages and unknowns never become negative training labels. The memory comparison uses the observed veto flag, excludes cases without a decision and is vulnerable to censoring.

Coinbase and Kraken public top-of-book observations are keyed by venue with latency, conservative quote age, side sizes, spread and imbalance. Kraken uses the older side time. A missing or stale book cannot fill. Separate 24h base volumes are joined only backwards by receipt time. Each diagnostic uses a 70/30 chronological split with a horizon gap and training-only medians. Compare price/volume/spread against additional imbalance for adverse bid moves, ask improvement and halving of displayed bid depth. These are observations, never high-frequency orders. Three survival and eighteen venue-specific paired diagnostics are ineligible for promotion. Do not use exploratory Brier differences for inferential claims.

## F · Knowledge, evidence and learning

[Structured literature](literature.json) contains all 21 supplied references in DOI order. Metadata was checked against Crossref and findings against available abstracts or extracts. No full-text replication or automated web monitoring is claimed. Exact sample bounds, costs and unverified estimates remain explicit unknowns. Run `python3 -m lab6.knowledge` to build the private citation-to-trial index. To add reviewed material pass `--import-file new.json` containing an array in the same schema, with unique IDs. Inputs are data only. Trade and decision journals, cohort observations, book quality, immutable predictions and failed hypothesis records supply empirical memory. Prediction files contain decision index, calibrated probability, estimated EV, approximate SE, selection flag and subsequently observed net target.

[Historical report](../reports/historical.md) · [Full registry](../reports/registry.csv) · [Deterministic manifest](../reports/rules-manifest.json) · [Model manifest](../reports/models-manifest.json). All 158 trials missed statistical qualification. No automatic retraining or new search is scheduled. The research desk continues gathering evidence and proposing at most three improvements nightly. A new generation requires new evidence and a new preregistered protocol. The current negative result never becomes a release.

## G · Shadow safety and operation

Run the following from the repository root. [Private cloud setup and recovery](cloud.md) installs the three services. [Prospective sample](../reports/field.md) covers liquidity and data limitations. Keep all historical work on your computer.

### Reproduce historical research on a Mac

Use Python 3.13, Git and an empty, disposable clone. The download needs public Binance archive access. The commands below register a reproduction with new timestamps and the current Git commit. It is never additional independent evidence. Historical releases remain in reports on the published branch. Do not erase existing results, edit the grid, or retry failed studies for a better result.

```bash
git clone --single-branch --branch codex/phase-6 https://github.com/mloioli02/ai-trading-lab.git ai-lab-reproduction
cd ai-lab-reproduction
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-research.txt
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python -m lab6.archive && python -m lab6.run rules && python -m lab6.run models && python -m lab6.report
python -m lab6.knowledge
python -m unittest discover -v
python -m unittest discover -s checks -v
```

The command writes private data under runs/phase6, and rebuilds the compact reports inside this disposable clone. It needs one successful run of each generation, in order. Check the normalized hashes against the original quality summary. Compare results in reports/registry.csv. For exact code provenance, see the two manifest commits. Three additional integration tests require the private Phase 5 history and books. With those available, use `LAB_TEST_RUNS=/absolute/path/to/runs python -m unittest tests.verify_private -v`.

### Shadow gate

```bash
python3 -m trading_lab.shadow --start
```

The expected result is **NO STRATEGY QUALIFIED.** No account is created. The cloud equivalent is `sudo docker compose exec liquid python -m trading_lab.shadow --start --db /liquid/paper.sqlite3`. The ledger is isolated in its own tables within the backed-up liquid database. Only candidates in both the reviewed code release list and qualification record can enroll. A future release needs a new identifier, verified manifest, commit, features, parameters, weights or fixed schedule, reviewed same-venue signal adapter and pinned execution and risk code. There is no adapter for any failed trial. The initial infrastructure supports one Coinbase USD market per account, delayed fills and retries, 60 bp taker and 10 bp modeled slippage per side, $5 minimum proxy and the hard risk wall. No Kraken or Binance book substitution. The minimum review periods are 60 elapsed days and 50 closes, then 90 days and 100 closes. Neither milestone can promote a portfolio.

### Monitoring and daily brief

The desk writes the prior UTC day at 00:05 with catch-up after interruptions. In the server checkout run `sudo cat desk-state/briefs/latest.txt`. For a local current-day preview with the default local database paths, run the following.

```bash
python3 -m trading_lab.desk --reports-only
```

For field analysis on a Mac with the research environment active, pass a new output path each time. Use databases from a consistent snapshot. This diagnostic is descriptive only.

```bash
python -m lab6.field snapshots/SET_NAME/state/live.sqlite3 snapshots/SET_NAME/liquid-state/paper.sqlite3 runs/phase6/field/SET_NAME
```

Review changes in data availability, spreads, top bid depth, book imbalance, failed fills and realized results. The desk compares adjacent UTC days when data support it. No prior day means no drift comparison. Historical regimes are fixed summaries. Live probability calibration, regime-conditioned prospective P&L and champion degradation remain unknown with zero qualified candidates. The sealed studies stay closed. Proposals require review and a separately registered test on new evidence. There is no automatic strategy search, internet literature crawler, hosted AI bill or automatic promotion.
