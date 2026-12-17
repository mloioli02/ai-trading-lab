# Production readiness and resources

## Decision for the operator

**Continue paper observation only. NO STRATEGY QUALIFIED.** Control, memory and conservative retain their existing rules and databases. Four rule families and two probability models were tested on BTC, ETH and SOL. Trend, volatility and breadth were used for diagnostics. Of 158 configurations, 128 were rejected and 30 had too few closes. All missed adjusted significance. For example, the median SOL breakout returned 3.16% at assumed costs and lost 5.10% at four times spread and slippage. A small improvement in average prediction error did not justify the more complex model. This generation is closed.

The [field sample](field.md) found four missing-liquidity entry failures and no fills. It does not measure long-run returns or establish whether book imbalance or the survival model helps. New evidence, independent review and explicit approval are required for any future active release. No strategy, subscription, wallet, exchange account or VM was enabled.

## Test record

The [Compose run](https://github.com/mloioli02/ai-trading-lab/actions/runs/49964650628) tested code at `a3394c6616166965c2399542d50373fc98c26b7e` on disposable Ubuntu 24.04. Docker was unavailable locally. The [workflow](../.github/workflows/paper.yml) uses a public-repository standard runner with read-only repository permissions. [GitHub Actions pricing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) applies.

A fresh clone of that revision passed 114 tests with Python 3.13.17. All 90 original offline tests are unchanged. There are nine more offline checks, three Phase 5 tests supplied with private development snapshots, and 12 research tests using checksum-verified archive data. No tests skipped. Shell syntax, dashboard JavaScript syntax and Compose service boundaries were checked separately. The shadow command returned the required negative verdict without creating an account.

Regenerating published tables from the saved results left the clone clean and reproduced the dashboard evidence byte for byte. We checked 15 module hashes across the two manifests against their Git commits and reconciled all annual trade totals and compounded returns. This check did not rerun selection or inspect the Phase 5 holdout. [Trial results](registry.csv) · [Historical benchmarks, stress, statistical and model diagnostics](historical.md) · [Reproduction instructions](../docs/phase6.md).

### Local research

The 92 rule trials took 6.21 seconds and the 66 predictive trials took 28.76 seconds excluding downloads. The latter used about 28.59 CPU seconds and 277 MiB sampled peak resident memory with one numerical worker. Data, cached raw files, diagnostics, predictions and saved results occupied about 111 MiB excluding the environment. Do not run these jobs in the cloud services.

Across predictive configurations, mean calibration error was 4.04%, 7.46% and 2.24% in the 2023, 2024 and 2025 outer folds. Median maximum absolute shift in standardized feature means from training was 0.84, 0.44 and 0.26 respectively. These descriptive averages include correlated variants. They show why calibration requires continued checking. Prospective prediction error cannot be estimated yet.

### Three services

The disposable test ran all 99 offline tests on the host and again inside the built image. It confirmed loopback binding on 127.0.0.1:8765, anonymous HTTP 401 and password-authenticated access to all three paper accounts. After a snapshot, the test forcibly terminated each service once. Docker reported one automatic restart per service. After stopping and restoring the earlier snapshot, all three returned healthy, a rollback copy existed and a further snapshot succeeded.

|Service|Maximum sampled memory|Maximum sampled CPU|State at first measurement|
|---|---:|---:|---:|
|Paper runner and dashboard|29.92 MiB|2.17%|1,476 KiB|
|Liquid collector|24.80 MiB|4.77%|300 KiB|
|Desk|18.84 MiB|0.00%|52 KiB|

Across simultaneous samples, maximum combined memory was 73.12 MiB and maximum combined CPU 4.78% of one core. The runner had 15.61 GiB available to containers. Samples can miss peaks, particularly at build, backup or startup. State totaled 1,828 KiB. Docker reported a 120,462,985-byte lab image. Image layers may be shared. The default network interface saw 444,981 bytes received and 102,879 sent over 39 seconds including startup. The lab uses host networking, so Docker's own zero network counter omits its traffic. Host measurements also include unrelated runner traffic. This cannot establish monthly transfer or regional availability.

## Capacity and cost

Prefer the [DigitalOcean $6 Basic machine](https://www.digitalocean.com/pricing/droplets) for continuous use after operator approval. It has 1 GiB RAM and 25 GiB disk. The $4 option has 512 MiB and 10 GiB. Both have one shared vCPU. A brief monitored pilot on $4 looks feasible from the container samples. Neither size was provisioned or endurance-tested. The measurements cannot establish a hard minimum. Allow for Linux, Docker, TLS, package upgrades, builds, backup rotation and traffic spikes outside the Python processes.

Storage is the larger uncertainty. Excluding the initial discovery page, the local smoke run added 246 launch records with 81,943 characters of metadata in 482 seconds. Were that pace sustained, metadata alone would add roughly 15 million characters per day before other observations, indexes, journals, snapshots or rollback sets. It is a sensitivity example, not a capacity forecast. Keep reviewed records. Recheck actual disk growth after 24 hours and weekly, export consistent sets off-host and plan expansion before free space falls below room for the next backup and normal growth.

|Monthly item|Expected cost|
|---|---:|
|Cloud if approved|$6 recommended, $4 limited pilot|
|Market data on current public feeds|$0|
|Hosted inference|$0|
|New software subscriptions|$0|

Excludes local electricity, taxes, transfer overages and any separately chosen offsite storage. No service was purchased. Standard free usage and personal Tailscale eligibility are assumed.

## What still requires deployment

Follow the [server guide](../docs/cloud.md) only after approving the infrastructure cost. Complete private Tailscale sign-in and set your own dashboard password. The installer requires an anonymous 401 over HTTPS. Check authenticated access on the computer and phone, then disconnect Tailscale and confirm a fresh request fails. No real tailnet, public DNS or operator devices were available for an end-to-end test. No public dashboard port should be opened.

Verify the host snapshot timer and copy a checked three-service set to private storage. Daily snapshots are on the same disk. They do not protect against VM loss. CI tested snapshot creation, restore and service restart. It cannot verify a calendar firing, the operator's credentials, transfer quotas, long outages, or cloud-region access to public feeds. Inspect Docker health and daily reports. Health checks flag stalled secondary services. Docker restarts exited processes. Only the original simulator has its own stalled-process watchdog. A healthy process may still lack quotes.
