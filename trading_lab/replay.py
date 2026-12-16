"""Replay one historical series, committing each experiment atomically."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Context, Decimal, localcontext
from itertools import chain
from pathlib import Path

from .engine import LOT, START, Account, Experiment, Fill, accounts
from .history import Observation, observations
from .strategies import Memory

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    market TEXT NOT NULL,
    first_time TEXT NOT NULL,
    last_time TEXT,
    observations INTEGER,
    series_sha256 TEXT,
    fee_rate TEXT NOT NULL,
    lot_size TEXT NOT NULL,
    memory_from INTEGER REFERENCES runs(id),
    memory_counts TEXT
);
CREATE TABLE IF NOT EXISTS experiments (
    run_id INTEGER PRIMARY KEY REFERENCES runs(id),
    mode TEXT NOT NULL,
    mint TEXT,
    settings_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS market_data (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    observed_at TEXT NOT NULL,
    close TEXT NOT NULL,
    liquidity_usd TEXT,
    fill_allowed INTEGER NOT NULL,
    features_json TEXT NOT NULL,
    PRIMARY KEY(run_id, observed_at)
);
CREATE TABLE IF NOT EXISTS decisions (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    strategy TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    signal_time TEXT NOT NULL,
    side TEXT NOT NULL,
    reason TEXT NOT NULL,
    outcome TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    strategy TEXT NOT NULL,
    signal_time TEXT NOT NULL,
    fill_time TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('buy', 'sell')),
    reason TEXT NOT NULL,
    price TEXT NOT NULL,
    quantity TEXT NOT NULL,
    fee TEXT NOT NULL,
    cash_after TEXT NOT NULL,
    position_after TEXT NOT NULL,
    UNIQUE(run_id, strategy, fill_time)
);
CREATE TABLE IF NOT EXISTS results (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    strategy TEXT NOT NULL,
    limits_json TEXT NOT NULL,
    starting_cash TEXT NOT NULL,
    cash TEXT NOT NULL,
    position TEXT NOT NULL,
    last_price TEXT NOT NULL,
    equity TEXT NOT NULL,
    peak_equity TEXT NOT NULL,
    halted INTEGER NOT NULL,
    fills INTEGER NOT NULL,
    PRIMARY KEY (run_id, strategy)
);
"""


@dataclass(frozen=True)
class Result:
    run_id: int
    bars: int
    last_price: Decimal
    accounts: list[Account]


def load_memory(db: sqlite3.Connection, source: int | None, market: str, start: datetime,
                mint: str | None = None) -> Memory:
    if source is None:
        return Memory()
    row = db.execute(
        """SELECT market, last_time, memory_counts, mint FROM runs
           LEFT JOIN experiments ON id = run_id WHERE id = ?""", (source,)
    ).fetchone()
    if row is None:
        raise ValueError(f"memory run {source} does not exist")
    if row[0] != market or row[3] != mint or datetime.fromisoformat(row[1]) >= start:
        raise ValueError("memory requires the same market and mint, and a strictly earlier run")
    return Memory(counts=json.loads(row[2]))


def log_fill(db: sqlite3.Connection, run_id: int, name: str, fill: Fill) -> None:
    db.execute(
        """INSERT INTO trades
           (run_id, strategy, signal_time, fill_time, side, reason,
            price, quantity, fee, cash_after, position_after)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (run_id, name, fill.order.signal_time.isoformat(), fill.observation.timestamp.isoformat(),
         fill.order.side, fill.order.reason, str(fill.price), str(fill.quantity),
         str(fill.fee), str(fill.cash), str(fill.position)),
    )


def replay(csv_path: Path, market: str, database: Path, memory_from: int | None = None,
           *, experiment: Experiment | None = None) -> Result:
    """Stream a CSV into a fresh set of accounts. Each invocation gets its own run ID."""
    market = market.upper()
    if not re.fullmatch(r"[A-Z0-9]{1,20}-USD", market):
        raise ValueError("provide a USD market such as BTC-USD")
    if memory_from is not None and not 1 <= memory_from <= 2**63 - 1:
        raise ValueError("memory run ID must be a positive SQLite integer")
    if csv_path.resolve() == database.resolve():
        raise ValueError("history and database must be separate files")

    with csv_path.open(encoding="utf-8-sig", newline="") as stream, localcontext(Context(prec=60)):
        bars = observations(stream)
        first = next(bars)
        if first.enriched:
            experiment = experiment or Experiment()
        rules = experiment or Experiment()
        database.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(SCHEMA)
            memory = load_memory(db, memory_from, market, first.timestamp, first.mint)
            traders = accounts(memory, experiment)
            cursor = db.execute(
                """INSERT INTO runs (market, first_time, fee_rate, lot_size, memory_from)
                   VALUES (?, ?, ?, ?, ?)""",
                (market, first.timestamp.isoformat(), str(rules.fee), str(LOT), memory_from),
            )
            run_id = cursor.lastrowid
            db.execute(
                "INSERT INTO experiments VALUES (?, ?, ?, ?)",
                (run_id, "matched" if experiment else "legacy", first.mint,
                 json.dumps(asdict(rules), default=str, sort_keys=True)),
            )
            digest = hashlib.sha256()
            for count, bar in enumerate(chain((first,), bars), start=1):
                digest.update(f"{bar.timestamp.isoformat()},{bar.close.normalize()}\n".encode())
                if bar.mint != first.mint:
                    raise ValueError("one mint per replay is required")
                stamp = bar.timestamp.isoformat()
                if experiment:
                    attributes = json.dumps(bar.features, sort_keys=True)
                    liquidity = None if bar.liquidity_usd is None else str(bar.liquidity_usd)
                    db.execute("INSERT INTO market_data VALUES (?, ?, ?, ?, ?, ?)",
                               (run_id, stamp, str(bar.close), liquidity, bar.fill_allowed, attributes))
                    metadata = [bar.mint, bar.liquidity_column, liquidity, bar.fill_allowed, attributes]
                    digest.update((json.dumps(metadata) + "\n").encode())
                for account in traders:
                    order = account.pending
                    fill = account.step(bar)
                    if order and account.rejected:
                        db.execute("INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?, ?)",
                                   (run_id, account.name, stamp, order.signal_time.isoformat(),
                                    order.side, order.reason, account.rejected))
                    if account.vetoed:
                        db.execute("INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?, ?)",
                                   (run_id, account.name, stamp, stamp, "buy", "strategy", "memory_veto"))
                    if fill is not None:
                        log_fill(db, run_id, account.name, fill)

            db.execute(
                """UPDATE runs SET last_time = ?, observations = ?, series_sha256 = ?,
                   memory_counts = ? WHERE id = ?""",
                (bar.timestamp.isoformat(), count, digest.hexdigest(), json.dumps(memory.counts), run_id),
            )
            for account in traders:
                db.execute(
                    """INSERT INTO results
                       (run_id, strategy, limits_json, starting_cash, cash, position,
                        last_price, equity, peak_equity, halted, fills)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (run_id, account.name, json.dumps(asdict(account.limits), default=str),
                     str(START), str(account.cash), str(account.quantity), str(bar.close),
                     str(account.equity(bar.close)), str(account.peak), account.halted, account.fills),
                )
            return Result(run_id, count, bar.close, traders)
