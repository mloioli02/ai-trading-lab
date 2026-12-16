# AI Trading Lab

Compare three independent paper accounts on the same historical cryptocurrency prices. Each starts with **$100.00 USD** and no asset holdings. Two rules provide benchmarks for a small online learning model.

The simulator runs offline. It has no wallet, credentials, exchange client, live order route, or data generator. Results describe one replay and provide no evidence of future profitability.

## Quick start

Use Python 3.11 or later with SQLite support. Everything runs from the repository root using the standard library. No installation or API key is required.

```sh
python3 -m unittest discover -v
python3 -m trading_lab tests/fixtures/coinbase_btc_usd.csv --market BTC-USD
```

The second command prints a run ID, the number of fills, remaining USD, asset quantity, final equity, and whether each account halted. It creates `runs/lab.sqlite3` locally. Rerunning the command appends a new experiment with fresh balances.

The included [test fixture](tests/fixtures/coinbase_btc_usd.csv) contains 41 daily Coinbase Bitcoin USD observations from January 19 through February 28, 2015. Source data comes from [Coinbase via FRED, series CBBTCUSD](https://fred.stlouisfed.org/data/CBBTCUSD). The two columns were renamed and the original dates and values retained. The fixture exercises accounting and timing. It is too short to evaluate a strategy.

## Replay your own history

Export one USD-quoted market at a consistent interval to a local UTF-8 CSV. Keep your own exports in the ignored `data/` directory. For example, after saving a BTC-USD file there, run

```sh
python3 -m trading_lab data/btc-usd.csv --market BTC-USD --db runs/research.sqlite3
```

| Required column | Format |
| --- | --- |
| `timestamp` | A calendar date (`YYYY-MM-DD`) or ISO 8601 date and time with `Z` or a numeric offset such as `+00:00`. Dates use midnight UTC for ordering. |
| `close` | Positive USD price in plain decimal notation, up to 16 whole and 18 fractional digits. |

Additional columns are ignored. The market label comes from `--market`. Check the instrument, interval and source before importing. The program cannot verify them. Timestamps must strictly increase after UTC conversion. Missing, duplicate, malformed or out-of-order rows fail the run. Gaps between timestamps remain gaps. The next available row is the next opportunity to fill.

## Strategy rules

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

## Accounting and risk

1. At each observation, fill the previous signal at the current recorded close. Deduct a simulated **0.10%** fee on each buy or sell. Buy sizes round down to a multiple of 0.00000001 asset units. Skip sizes below one lot.
2. Mark equity as cash plus holdings at the current close. Track the highest equity since the initial $100. A drawdown at or beyond the threshold permanently blocks new entries for that account in this run and requests a full exit.
3. Check the entry-price stop, then the strategy. An account holds at most one long position. It cannot borrow, short, or add to an existing position. If a strategy no longer wants the position, request a full exit.
4. Queue the decision for the next observation. At end of input, pending orders remain unfilled and open holdings are valued at the last close. No extra prices or liquidation fills are generated.

Caps apply to available cash at entry. Risk thresholds trigger decisions and cannot guarantee an exit price or a maximum loss. The model assumes full fills and omits spread, slippage, liquidity limits, taxes and intrabar moves. Fees and thresholds are experiment settings, not estimates of exchange terms.

## Inspect a run

SQLite stores each successful run in a single transaction. A bad row rolls back the entire experiment. Monetary values and quantities use decimal arithmetic and are saved as text to preserve precision. The console rounds USD to cents.

- `runs` records the market, UTC range, row count, SHA-256 of normalized observations, fee, lot size, memory source and resulting counts.
- `trades` records each fill with signal and fill times, strategy, side, reason, price, quantity, fee and resulting balances.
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
