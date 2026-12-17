# AI Trading Lab

Compare three independent paper accounts on live public observations or historical prices. Each starts with **$100.00 USD** and no asset holdings. The control and conservative strategies provide benchmarks for the memory strategy.

Historical replay runs offline. The continuous runner and collector make read-only public HTTPS requests. The lab has no wallet, trading credentials, exchange client, live order route, or data generator. No results establish future profitability.

## Phase 6 · Evidence and continuous paper observation

**NO STRATEGY QUALIFIED.** Of 158 registered historical trials, 128 were rejected and 30 were inconclusive. The three original portfolios remain unchanged. No shadow account was opened. The cloud services collect public market data, simulate the original experiment and prepare reports. The separate Mac workflow handles historical research.

[Executive summary, tests and cost](reports/production.md) · [Reproduce the study](docs/phase6.md) · [Private cloud setup](docs/cloud.md) · [Historical results and calibration](reports/historical.md) · [Registry](reports/registry.csv) · [Knowledge base](docs/literature.json) · [Field observations](reports/field.md)

## Phase 5 · autonomous research desk

On macOS or Linux with Python 3.11+ run a private liquid-market sample and research cycle from this checkout.

```sh
python3 -m trading_lab.liquid --once && python3 -m trading_lab.desk
```

This uses free public data for BTC, ETH and SOL. It keeps the original benchmark database separate. The first study rejected all six candidates. New liquid accounts require a validated version and explicit operator approval. The three original simulations still run independently.

[Research guide and costs](docs/desk.md) · [Coverage and validation findings](docs/phase5-results.md) · [Agent rules](AGENTS.md) · [Upgrade a Phase 4 server](docs/cloud.md#upgrade-from-phase-4-or-5)

## Run continuously in the cloud

Follow the [one-command Ubuntu deployment guide](docs/cloud.md) for a private password-protected dashboard on your computer and phone. Docker resumes all three strategies from persistent SQLite storage, checks the runner, and makes daily backups. The dashboard separates estimated executable value, stale holdings and blocked exits, and includes daily UTC performance summaries and system health.

See [free market feeds and validation results](docs/feeds.md) for batch lookups, fallback quote checks and liquidity limits. No cloud account is required for local use.

## Start the continuous paper lab

From the repository root with Python 3.11+ and SQLite support, run

```sh
python3 -m trading_lab.live
```

Open [the local dashboard](http://127.0.0.1:8765). The process discovers Pump.fun launches, samples a limited watchlist and updates three simulated portfolios. It needs network access for free public data only. There are no external Python dependencies or API credentials. Stop with Ctrl+C. Repeating the command resumes the same SQLite database at `runs/live.sqlite3`. Use a different `--db` path for a clean experiment. Run one process per database.

The dashboard refreshes every five seconds. The default sampling cycle is one minute. A new run starts with empty history and three balances of $100 each. Only fresh quotes with sufficient pool liquidity can fill a simulated order. See the [continuous operation guide](docs/continuous.md) for settings, accounting, recovery, memory and limitations.

## Offline quick start

Use Python 3.11 or later with SQLite support. Everything runs from the repository root using the standard library. No installation or API key is required.

```sh
python3 -m unittest discover -v
python3 -m trading_lab tests/fixtures/coinbase_btc_usd.csv --market BTC-USD
```

The second command prints a run ID, the number of fills, remaining USD, asset quantity, final equity, and whether each account halted. It creates `runs/lab.sqlite3` locally. Rerunning the command appends a new experiment with fresh balances.

The included [test fixture](tests/fixtures/coinbase_btc_usd.csv) contains 41 daily Coinbase Bitcoin USD observations from January 19 through February 28, 2015. Source data comes from [Coinbase via FRED, series CBBTCUSD](https://fred.stlouisfed.org/data/CBBTCUSD). The two columns were renamed and the original dates and values retained. The fixture exercises accounting and timing. It is too short to evaluate a strategy.

## Phase 2 matched experiments

For a controlled comparison, use the matched mode. These example cost settings are stress-test inputs. Supply your own assumptions for the market being studied.

```sh
python3 -m trading_lab tests/fixtures/coinbase_btc_usd.csv --market BTC-USD --matched --position-pct 8 --fee-bps 10 --slippage-bps 20 --fixed-fee-usd 0.01
python3 -m trading_lab tests/fixtures/coinbase_btc_usd.csv --market BTC-USD --position-pct 8 --memory-off
```

The **baseline** and **memory** accounts both use the same rising-close signal, position limits, next-observation pricing, risk checks and exit rules. Only the memory account can veto a proposed entry. It requires at least two completed examples for that direction and a strict majority of gains. Its vote never forces an exit or creates a new signal. The model still learns from every completed example. With `--memory-off` both accounts should produce identical fills for identical inputs. Keep all other settings fixed when comparing experiments.

All Phase 2 flags and recognized token columns activate matched mode. The original two-column invocation retains Phase 1 behavior for reproducible older runs. The CLI labels each run `matched` or `legacy`. From Python, pass `experiment=Experiment(allocation=Decimal("0.08"))` to `replay`, importing `Experiment` from `trading_lab.engine`.

| Option | Meaning and default |
| --- | --- |
| `--position-pct 8` | Spend at most 8% of available cash including fees, initially $8. Without a setting the original caps apply. The conservative account keeps the smaller of the chosen size and 10%. |
| `--fee-bps`, `--fixed-fee-usd` | Percentage fee in basis points plus a flat USD charge per successful fill. Defaults are 10 bps and $0. One basis point is 0.01%. |
| `--slippage-bps` | Increase the next close for buys and decrease it for sells. Default 0. Equity uses the unadjusted close. |
| `--max-liquidity-pct` | Maximum share of reported pool USD liquidity per fill. Defaults to 1% when depth is present. Explicit use requires depth. |
| `--require-liquidity` | Reject attempts when depth is missing. This is automatic for a mint or a CSV with a liquidity column. |

Fills are all-or-none. Reject orders above the liquidity cap, below one lot, with unavailable cash or with a `fill_allowed` value of `0`. Rejections leave cash and holdings unchanged. Re-evaluate ordinary signals on the new bar. A rejected stop or drawdown exit remains pending until it fills or history ends. No random failures, fee for failed transactions, partial fills, latency model or bonding-curve math are assumed. A halted account can still hold an illiquid asset. Inspect its remaining units before interpreting equity.

## Collect recent Pump.fun launches

The separate standard-library collector uses public, keyless GET requests. It needs internet access and working TLS certificates. It never subscribes to trading streams, connects a wallet, or submits orders. To collect one page, run

```sh
python3 -m trading_lab.pump discover data/launches.json
```

The command prints up to five recent mint addresses from the page. Inspect the JSON for the full set. If `more=True`, pass the printed cursor to `discover data/next.json --since CURSOR`. Use a new output name for each page. Choose a mint from the saved page and replace the placeholder below. The sampling example attempts five observations a minute apart.

```sh
python3 -m trading_lab.pump sample data/launches.json MINT_FROM_PAGE data/token.csv --samples 5 --interval 60
python3 -m trading_lab data/token.csv --market PUMP-USD --position-pct 8 --db runs/pump.sqlite3
```

Use a separate CSV for each mint. The market label is descriptive. Memory reuse also requires an exact mint match. A sample can fail if a token stops trading, the quote disappears or the provider limits requests. Earlier rows remain available. A single observation cannot produce a fill. Avoid joining across outages without reviewing the gap. A recorded price with unknown liquidity cannot fill a trade.

[Source assessment, pricing, rate limits and field definitions](docs/phase2-research.md) · [GitHub publishing diagnosis and steps](docs/github-publishing.md)

## Replay your own history

Export one USD-quoted market at a consistent interval to a local UTF-8 CSV. Keep your own exports in the ignored `data/` directory. For example, after saving a BTC-USD file there, run

```sh
python3 -m trading_lab data/btc-usd.csv --market BTC-USD --db runs/research.sqlite3
```

| Required column | Format |
| --- | --- |
| `timestamp` | A calendar date (`YYYY-MM-DD`) or ISO 8601 date and time with `Z` or a numeric offset such as `+00:00`. Dates use midnight UTC for ordering. |
| `close` | Positive USD price in plain decimal notation, up to 16 whole and 18 fractional digits. |

Optional columns include `mint`, `liquidity_usd`, `fill_allowed` (1 or 0), `launched_at`, `market_cap_usd`, `top10_share`, `deployer`, `dev_bought_share`, `dev_sold_share_of_bought`, `dev_sold_sol`, `early_buy_share`, and `bundled_supply_share`. Shares are fractions from 0 through 1. Blank optional metrics stay unknown. Launch time supplies age in seconds. Include only point-in-time verified measurements. The collector leaves confirmed bundled supply blank. Features are logged for research. Only liquidity and fill availability affect execution. Unrecognized columns are ignored. The market label comes from `--market`. Check the instrument, interval and source before importing. The program cannot verify them. Timestamps must strictly increase after UTC conversion. Missing, duplicate, malformed or out-of-order rows fail the run. Gaps between timestamps remain gaps. The next available row is the next opportunity to fill.

## Original Phase 1 strategy rules

| Account | When it wants to own the asset | Entry cap including fee | Stop below entry | Halt from peak equity |
| --- | --- | ---: | ---: | ---: |
| Baseline | The latest close exceeded the preceding close | 25% | 5% | 5% |
| Memory | At least two completed examples of this direction exist and a strict majority gained after entry | 25% | 5% | 5% |
| Conservative | The last three close-to-close changes were all positive | 10% | 3% | 2.5% |

The memory model groups signals by whether the price moved up, down, or stayed flat. For a signal at observation *t*, it records a gain only if the price at *t+2* exceeds that at *t+1*, the earliest possible entry. It learns from every completed example, including moves it sat out. This prediction uses gross price changes. The account pays fees on simulated fills.

By default, every run learns from scratch. To seed the model from an earlier run in the same database, supply that run's ID and a later CSV.

```sh
python3 -m trading_lab data/later-btc-usd.csv --market BTC-USD --memory-from 1
```

The source must have the same market and end strictly before the new file begins. Only the direction counts carry over. Cash, positions, risk state and pending signals reset. Use the same observation interval for both files.

## Original accounting defaults and risk checks

1. At each observation, fill the previous signal at the current recorded close. Deduct a simulated **0.10%** fee on each buy or sell. Buy sizes round down to a multiple of 0.00000001 asset units. Skip sizes below one lot.
2. Mark equity as cash plus holdings at the current close. Track the highest equity since the initial $100. A drawdown at or beyond the threshold permanently blocks new entries for that account in this run and requests a full exit.
3. Check the entry-price stop, then the strategy. An account holds at most one long position. It cannot borrow, short, or add to an existing position. If a strategy no longer wants the position, request a full exit.
4. Queue the decision for the next observation. At end of input, pending orders remain unfilled and open holdings are valued at the last close. No extra prices or liquidation fills are generated.

Caps apply to available cash at entry. Risk thresholds trigger decisions and cannot guarantee an exit price or a maximum loss. The original two-column replay assumes full fills and omits spread, slippage, liquidity limits, taxes and intrabar moves. Fees and thresholds are experiment settings, not estimates of exchange terms.

## Inspect a run

SQLite stores each successful run in a single transaction. A bad row rolls back the entire experiment. Monetary values and quantities use decimal arithmetic and are saved as text to preserve precision. The console rounds USD to cents.

- `runs` records the market, UTC range, row count, SHA-256 of normalized observations, fee, lot size, memory source and resulting counts.
- `trades` records each fill with signal and fill times, strategy, side, reason, price, quantity, fee and resulting balances.
- `experiments` records mode, mint and execution settings. Pre-upgrade runs remain intact without these rows.
- `market_data` stores the matched run's observations, raw prices, available liquidity, fill eligibility and timestamped token attributes. Compare the raw close with the executed price in `trades` to inspect slippage.
- `decisions` records memory vetoes and rejected attempts separately from successful fills. A veto is not a failed transaction.
- `results` records each account's limits, starting cash, final balances, last price, equity, high-water mark, halt status and fill count.

To inspect the latest run with Python, use

```sh
python3 - <<'PY'
import sqlite3
with sqlite3.connect("runs/lab.sqlite3") as db:
    for row in db.execute("""
        SELECT strategy, signal_time, fill_time, side, reason, price, quantity, fee
        FROM trades WHERE run_id = (SELECT MAX(id) FROM runs) ORDER BY id
    """):
        print(*row)
PY
```

For further experiments, add a strategy implementing `wants_position(price)` in [strategies.py](trading_lab/strategies.py) and register it with explicit limits in [engine.py](trading_lab/engine.py). The engine owns position sizing, fills and risk exits. Run the test suite after changing any assumptions.
