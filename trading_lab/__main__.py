"""Command-line entry point for offline replays."""

import argparse
import csv
import sqlite3
from pathlib import Path

from .replay import replay


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m trading_lab", description="Replay a historical CSV in three paper accounts.")
    parser.add_argument("history", type=Path, help="local CSV with timestamp and close")
    parser.add_argument("--market", required=True, help="single USD pair, e.g. BTC-USD")
    parser.add_argument("--db", type=Path, default=Path("runs/lab.sqlite3"), help="SQLite log path")
    parser.add_argument("--memory-from", type=int, help="earlier run ID in the same database")
    args = parser.parse_args()
    try:
        result = replay(args.history, args.market, args.db, args.memory_from)
    except (OSError, ValueError, csv.Error, sqlite3.Error) as exc:
        parser.error(str(exc))

    print(f"Paper run {result.run_id} | {args.market.upper()} | {result.bars} observations | {args.db}")
    print(f"{'Strategy':<15} {'Fills':>5} {'Cash USD':>12} {'Asset units':>18} {'Equity USD':>12}  Halted")
    for account in result.accounts:
        print(f"{account.name:<15} {account.fills:>5} {account.cash:>12.2f} "
              f"{account.quantity:>18.8f} {account.equity(result.last_price):>12.2f}  "
              f"{'yes' if account.halted else 'no'}")


if __name__ == "__main__":
    main()
