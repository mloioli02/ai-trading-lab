# Running the paper lab

Run `python3 -m trading_lab.live` from the repository root and open [127.0.0.1:8765](http://127.0.0.1:8765). The server binds only to the loopback address. It serves a dashboard and a read-only `/api/status` snapshot. No wallet software, exchange connections, external scripts, paid fallbacks or order submission paths are present. This process only runs while the computer is awake and the command remains active.

Use `--cycles 2 --db runs/check.sqlite3 --port 8766` for a bounded check. A zero cycle count means continuous operation. Use `--help` for all options. Keep the same flags on restart. Flags apply to subsequent decisions and fills, including previously queued orders. To compare settings fairly, give each experiment its own database.

## From discovery to fills

1. Read one page of creation events from [PumpData](https://pumpdata.fun/pump-fun-api) each cycle. Record the cursor and new mints together. A backlog means discovery is behind. After a long interruption the feed can no longer supply the missing history. The runner logs the gap and resumes from recent launches.
2. Select up to six mints by reported market cap at discovery, breaking ties by recency and mint. New candidates must be at most 15 minutes old. A sample normally stays for ten minutes. Repeatedly unavailable quotes can free its slot after two minutes. Holdings, pending orders and due rejection checks take priority. This biases the sample toward already active tokens. It does not represent every launch.
3. Request a current price and optional cached holder screen from PumpData. Use [batch pool data and timestamped fallbacks](feeds.md) from DEX Screener and GeckoTerminal. Reject missing, stale, duplicate and out-of-order prices. A missing pool value remains unknown. The deployer information is frozen at scan time. [Field definitions and source limits](phase2-research.md) describe the limitations. Early buying is never labeled confirmed bundled supply.
4. Each accepted observation is committed atomically with all three account updates, orders, equity marks and journal entries. A unique mint and provider trade timestamp prevent double fills. After restart, the last prices, pending exits, balances, peaks, cooldowns, history and discovery cursor survive.
5. The control and memory strategies require a rising close. The conservative strategy requires three consecutive rises and caps its allocation at 4%. A gap over 180 seconds resets the streak. Only the memory entry veto differs between the first two strategies. Use `--memory-off` on a new database for a parity check.

## Simulation settings

| Setting | Default and behavior |
| --- | --- |
| `--position-pct` | 8% of available cash at fill, including fees. Each account can have up to four positions or reserved entry slots. A mint can have only one position per account. No additions, borrowing or shorts. |
| `--stop-pct` | 6% below executed entry. A threshold queues an exit. A later observed price determines the proceeds. |
| `--activation-pct`, `--trail-pct` | After a 6% rise above entry, queue an exit on a 5% decline from the highest observed mark. |
| Holding and re-entry | Queue an exit after 30 minutes. Re-entry is blocked for 30 minutes after a filled sale of that mint in that account. |
| Drawdown | A peak-to-equity loss of 5% for control and memory or 2.5% for conservative queues exits and latches a halt on new entries. Halts persist across restarts. |
| `--latency` | At least 2 seconds from the decision to a strictly later provider trade. Orders wait for the next usable poll. Entry requests expire after 180 seconds. Exit requests persist until filled. |
| `--fee-bps`, `--fixed-fee-usd` | 100 bps (1%) of fill value plus $0.01 on each successful fill. Failed attempts incur no charge. |
| `--slippage-bps` | 50 bps adverse movement plus twice the order value divided by reported pool liquidity, approximating impact against half the pool. Round quantities down to eight decimals. |
| `--max-liquidity-pct` | Reject an order above 1% of the latest pool liquidity, including exits. All-or-none fills. Unpriced positions remain open and may become unsellable. |
| `--interval`, `--watch` | Minimum 60 seconds per cycle. One to twelve watch slots. Protected orders and follow-ups can exceed the requested number. |

These cost, timing, trail and capacity settings are modeling assumptions. Actual fees, available depth, routing, partial fills, bonding curves, intrabar price paths, network inclusion and priority costs are unknown. A stop can lose more than 6%. A stale mark is not evidence that an exit is possible.

## How memory works

The `journal` stores pre-entry facts at signal time. Every closed position carries these same facts and P&L net of both fills. The `losses` SQLite view selects losing trades across all strategies. Memory learns from completed control trades only to avoid learning solely from the tokens it chose to admit. It never uses future closes or rejected-token follow-ups as training data.

For each other mint, consider its latest trade among the last 500 control exits **strictly before** the candidate signal. A match needs at least three jointly observed features and identical bands for all jointly observed features. Each row below lists the lower bounds of the middle and upper bands.

| Feature | Middle | Upper |
| --- | ---: | ---: |
| Token age | 300 s | 900 s |
| Market capitalization | $10,000 | $50,000 |
| Liquidity | $5,000 | $20,000 |
| Deployer share sold relative to purchases | 10% | 75% |
| Top ten holder share | 20% | 50% |
| First ten seconds' buy share | 15% | 50% |

With fewer than three matched mints, report insufficient history and allow the control signal. At least two-thirds losses triggers a veto. At most one-third is labeled low observed loss rate. Other cases are mixed. These labels describe past outcomes and are not calibrated estimates of safety. The dashboard shows counts, bands and reasons.

Liquidity rejections and memory vetoes are recorded even when no position opens. The first real quote whose trade time reaches each 5- or 30-minute horizon and whose receipt falls within two minutes of that horizon supplies a gross price comparison. Missing quotes remain blank. These comparisons ignore costs and do not represent executable profits.

## Operation and data quality

The runner spaces requests at least two seconds apart per provider within a process. It uses only the free endpoints described in the source assessment. A numeric quota for the specific keyless PumpData feeds could not be confirmed. HTTP 429 and network failures trigger persisted exponential backoff starting at one minute, respecting longer Retry-After values. A 402 pauses the provider for a day. There is no payment mechanism. The collector continues with available sources and tries again on subsequent cycles.

The dashboard distinguishes cash, marked equity, estimated net executable value and stale or blocked marks. See [the dashboard guide](cloud.md#3-read-the-dashboard) for daily reporting and valuation details. Realized P&L includes fees on both fills. Unrealized P&L subtracts entry cost from last observed value and excludes future exit costs. Win rate uses completed trades only. Drawdown and chart values use the most recent mark per holding, which can be stale. Times are local in the browser and UTC epoch seconds in the database. The activity tables show the latest 100 records per category. The database keeps trade history and observations, so monitor disk usage for long runs.

Run `python3 -m unittest discover -v` offline. The eight [recorded snapshots](../tests/fixtures/pump_live.csv) were collected on December 16, 2026 with the Phase 2 collector from public PumpData and DEX Screener responses. Missing liquidity is intentionally blank. Test-specific stress settings exercise accounting and failures without creating prices.

## Inspect a stopped experiment

To view any existing live database without fetching more market data, run `python3 -m trading_lab.dashboard runs/live.sqlite3`. Open the local dashboard as above. This command is read-only. Replace the path with the saved experiment you want to inspect.

The December 16, 2026 smoke test ran five one-minute cycles and then restarted for one more. It recorded 603 launches, attempted 36 snapshots, accepted 17 fresh observations across five mints and found four with matched depth. One cached screener request returned HTTP 401. Control and memory each bought once. After the mark fell, both queued stops and the next quote was unavailable. Both exits remained pending through the restart, with no duplicate purchases. Each had $92 cash and $97.05 in last-mark equity. Conservative held $100 cash. There were no closed trades or measured win rates. These figures exercise error handling and cannot measure whether memory helps. Runtime databases are excluded from Git.
