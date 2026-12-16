import csv
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal, localcontext
from pathlib import Path

from trading_lab.history import observations
from trading_lab.replay import replay

FIXTURE = Path(__file__).parent / "fixtures" / "coinbase_btc_usd.csv"
LINES = FIXTURE.read_text().splitlines()


class HistoryTests(unittest.TestCase):
    def test_reject_malformed_or_unordered_history(self):
        header, first, second = LINES[:3]
        bad_inputs = [
            [], [header], ["date,close", first], ["timestamp,close,close", first],
            [header, first, first], [header, second, first], [header, first + ","],
            [header, first.split(",")[0]], [header, '"'], [header, "invalid," + first.split(",")[1]],
            [header, first.replace(",", "T00:00:00,")],
        ]
        bad_inputs.extend([header, first.split(",")[0] + "," + value]
                          for value in ("", "NaN", "Infinity", "-1", "0", "1e999", "."))
        for lines in bad_inputs:
            with self.subTest(lines=lines), self.assertRaises((ValueError, csv.Error)):
                list(observations(lines))

    def test_timezone_normalization_and_duplicate_detection(self):
        first = LINES[1].replace(",", "T00:00:00Z,")
        equivalent = LINES[1].replace(",", "T01:00:00+01:00,")
        self.assertEqual(list(observations([LINES[0], equivalent])), list(observations(LINES[:2])))
        with self.assertRaisesRegex(ValueError, "strictly increase"):
            list(observations([LINES[0], first, equivalent]))

    def test_gaps_are_preserved(self):
        self.assertEqual(len(list(observations([*LINES[:2], LINES[-1]]))), 2)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "runs" / "lab.sqlite3"
        self.csv = Path(directory.name) / "history.csv"

    def query(self, sql, *params):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(sql, params).fetchall()

    def subset(self, rows):
        self.csv.write_text("\n".join([LINES[0], *rows]) + "\n")
        return self.csv

    def test_repeatable_and_durable_across_processes(self):
        first = replay(FIXTURE, "BTC-USD", self.db)
        self.assertEqual(first.bars, 41)
        cmd = [sys.executable, "-m", "trading_lab", str(FIXTURE), "--market", "BTC-USD",
               "--db", str(self.db)]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        self.assertIn("Paper run 2", proc.stdout)
        self.assertEqual(self.query("SELECT count(*) FROM results"), [(6,)])
        self.assertEqual(self.query("SELECT count(DISTINCT series_sha256) FROM runs"), [(1,)])
        sql = """SELECT strategy, signal_time, fill_time, side, reason, price, quantity,
                 fee, cash_after, position_after FROM trades WHERE run_id=? ORDER BY id"""
        trades = self.query(sql, first.run_id)
        self.assertEqual(len(trades), 16)
        self.assertEqual(trades, self.query(sql, 2))
        history = list(observations(LINES))
        next_bars = {a.timestamp.isoformat(): b for a, b in zip(history, history[1:])}
        for _, signal, filled, _, _, price, *_ in trades:
            self.assertEqual(filled, next_bars[signal].timestamp.isoformat())
            self.assertEqual(Decimal(price), next_bars[signal].close)

    def test_failed_import_rolls_back_every_fill_and_keeps_prior_run(self):
        replay(FIXTURE, "BTC-USD", self.db)
        with self.assertRaisesRegex(ValueError, "strictly increase"):
            replay(self.subset([*LINES[1:], LINES[1]]), "BTC-USD", self.db)
        for table in ("runs", "trades", "results"):
            key = "id" if table == "runs" else "run_id"
            self.assertEqual(self.query(f"SELECT DISTINCT {key} FROM {table}"), [(1,)])

    def test_end_of_input_neither_fills_pending_signal_nor_liquidates(self):
        before = replay(self.subset(LINES[1:4]), "BTC-USD", self.db)
        self.assertEqual(before.accounts[0].fills, 0)
        after = replay(self.subset(LINES[1:5]), "BTC-USD", self.db)
        baseline = after.accounts[0]
        self.assertEqual(baseline.fills, 1)
        self.assertGreater(baseline.quantity, 0)
        equity, = self.query("SELECT equity FROM results WHERE run_id=2 AND strategy='baseline'")[0]
        self.assertEqual(Decimal(equity), baseline.cash + baseline.quantity * after.last_price)

    def test_memory_reuse_requires_strictly_earlier_same_market(self):
        earlier = replay(self.subset(LINES[1:11]), "BTC-USD", self.db)
        for market, rows, source in (("BTC-USD", LINES[10:], earlier.run_id),
                                     ("ETH-USD", LINES[11:], earlier.run_id),
                                     ("BTC-USD", LINES[11:], 999)):
            with self.assertRaises(ValueError):
                replay(self.subset(rows), market, self.db, source)
        later = replay(self.subset(LINES[11:13]), "BTC-USD", self.db, earlier.run_id)
        counts = self.query("SELECT memory_counts FROM runs ORDER BY id")
        self.assertEqual(counts[0], counts[1])
        self.assertGreater(sum(map(sum, json.loads(counts[0][0]).values())), 0)
        self.assertEqual(later.accounts[1].cash, Decimal("100.00"))
        self.assertEqual(self.query("SELECT memory_from FROM runs ORDER BY id"), [(None,), (1,)])

    def test_reused_memory_changes_a_later_decision_without_future_data(self):
        early = replay(self.subset(LINES[1:8]), "BTC-USD", self.db)
        later = self.subset(LINES[14:17])
        cold = replay(later, "BTC-USD", self.db)
        warm = replay(later, "BTC-USD", self.db, early.run_id)
        self.assertEqual(cold.accounts[1].fills, 0)
        self.assertEqual(warm.accounts[1].fills, 1)
        self.assertEqual(cold.accounts[0], warm.accounts[0])
        self.assertEqual(cold.accounts[2], warm.accounts[2])

    def test_decimal_context_does_not_change_persisted_results(self):
        with localcontext() as ctx:
            ctx.prec = 6
            replay(FIXTURE, "BTC-USD", self.db)
        replay(FIXTURE, "BTC-USD", self.db)
        self.assertEqual(self.query("SELECT count(DISTINCT equity) FROM results GROUP BY strategy"),
                         [(1,), (1,), (1,)])

    def test_missing_file_and_non_usd_market_fail_without_database(self):
        with self.assertRaises(FileNotFoundError):
            replay(self.csv, "BTC-USD", self.db)
        with self.assertRaises(ValueError):
            replay(FIXTURE, "BTC-EUR", self.db)
        self.assertFalse(self.db.exists())
