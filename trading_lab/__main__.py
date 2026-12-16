"""Command-line entry point for offline replays."""

import argparse
import csv
import sqlite3
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .engine import Experiment
from .replay import replay


def decimal_arg(value: str) -> Decimal:
    try:
        number = Decimal(value)
        if number.is_finite() and -18 <= number.as_tuple().exponent <= 6:
            return number
    except InvalidOperation:
        pass
    raise argparse.ArgumentTypeError("expected a finite decimal with at most 18 decimal places")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m trading_lab", description="Replay a historical CSV in three paper accounts.")
    parser.add_argument("history", type=Path, help="local CSV with timestamp and close")
    parser.add_argument("--market", required=True, help="single USD pair, e.g. BTC-USD")
    parser.add_argument("--db", type=Path, default=Path("runs/lab.sqlite3"), help="SQLite log path")
    parser.add_argument("--memory-from", type=int, help="earlier run ID in the same database")
    group = parser.add_argument_group("matched comparison (any option enables Phase 2)")
    group.add_argument("--matched", action="store_true", help="baseline plus memory entry veto")
    group.add_argument("--memory-off", action="store_true", help="disable veto for a parity check")
    group.add_argument("--position-pct", type=decimal_arg, help="cash cap in percent, e.g. 8")
    group.add_argument("--fee-bps", type=decimal_arg, help="per fill, default 10")
    group.add_argument("--fixed-fee-usd", type=decimal_arg, help="extra cost per fill in USD")
    group.add_argument("--slippage-bps", type=decimal_arg, help="adverse price move per fill")
    group.add_argument("--max-liquidity-pct", type=decimal_arg, help="require and cap pool share")
    group.add_argument("--require-liquidity", action="store_true", help="reject missing liquidity")
    args = parser.parse_args()
    try:
        options = (args.position_pct, args.fee_bps, args.slippage_bps, args.fixed_fee_usd,
                   args.max_liquidity_pct)
        experiment = None
        if args.matched or args.memory_off or args.require_liquidity or any(v is not None for v in options):
            experiment = Experiment(
                allocation=args.position_pct / 100 if args.position_pct is not None else None,
                fee=args.fee_bps / 10000 if args.fee_bps is not None else Decimal("0.001"),
                fixed_fee=args.fixed_fee_usd or Decimal(0),
                slippage=(args.slippage_bps or Decimal(0)) / 10000,
                liquidity_fraction=(args.max_liquidity_pct if args.max_liquidity_pct is not None
                                    else Decimal(1)) / 100,
                require_liquidity=args.require_liquidity or args.max_liquidity_pct is not None,
                memory_enabled=not args.memory_off,
            )
        result = replay(args.history, args.market, args.db, args.memory_from, experiment=experiment)
    except (OSError, ValueError, csv.Error, sqlite3.Error) as exc:
        parser.error(str(exc))

    mode = "matched" if result.accounts[1].memory is not None else "legacy"
    print(f"Paper run {result.run_id} | {mode} | {args.market.upper()} | {result.bars} observations | {args.db}")
    print(f"{'Strategy':<15} {'Fills':>5} {'Rejected':>8} {'Cash USD':>12} {'Asset units':>18} {'Equity USD':>12}  Halted")
    for account in result.accounts:
        print(f"{account.name:<15} {account.fills:>5} {account.rejections:>8} {account.cash:>12.2f} "
              f"{account.quantity:>18.8f} {account.equity(result.last_price):>12.2f}  "
              f"{'yes' if account.halted else 'no'}")


if __name__ == "__main__":
    main()
