import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path

from trading_lab.engine import CAUTIOUS, START, Account, Experiment, STANDARD, accounts
from trading_lab.history import observations
from trading_lab.replay import replay
from trading_lab.strategies import Baseline, Memory

FIXTURE = Path(__file__).parent / "fixtures" / "coinbase_btc_usd.csv"
BARS = list(observations(FIXTURE.read_text().splitlines()))


class ExperimentTests(unittest.TestCase):
    def test_disabled_memory_matches_control_bar_for_bar(self):
        config = Experiment(allocation=D(".08"), fee=D(".002"), slippage=D(".003"),
                            fixed_fee=D(".02"), memory_enabled=False)
        control, learner, cautious = accounts(Memory(), config)
        self.assertIs(control.limits, learner.limits)
        self.assertIs(control.experiment, learner.experiment)
        self.assertEqual(cautious.limits.allocation, D(".08"))
        for bar in BARS:
            self.assertEqual(control.step(bar), learner.step(bar))
            self.assertEqual(control.pending, learner.pending)
            self.assertEqual(control.cash, learner.cash)
            self.assertEqual(control.quantity, learner.quantity)
            self.assertEqual(control.halted, learner.halted)
        self.assertGreater(control.fills, 0)

    def test_memory_only_vetoes_entries(self):
        control, learner, _ = accounts(Memory(), Experiment())
        vetoes = 0
        for bar in BARS:
            control.step(bar)
            learner.step(bar)
            self.assertEqual(control.strategy, learner.strategy)
            self.assertIsInstance(learner.strategy, Baseline)
            if learner.vetoed:
                vetoes += 1
                self.assertIsNone(learner.pending)
            if learner.pending and learner.pending.side == "buy":
                self.assertGreater(bar.close, previous)
            previous = bar.close
        self.assertGreater(vetoes, 0)

    def test_adverse_slippage_and_fees_both_sides(self):
        cfg = Experiment(allocation=D(".08"), fee=D(".0025"),
                         fixed_fee=D(".01"), slippage=D(".01"))
        trader = accounts(Memory(), cfg)[0]
        buy, sell = [f for bar in BARS[:10] if (f := trader.step(bar))]
        self.assertEqual(buy.price, buy.observation.close * D("1.01"))
        self.assertEqual(sell.price, sell.observation.close * D(".99"))
        self.assertLessEqual(START - buy.cash, D("8"))
        for fill in (buy, sell):
            self.assertEqual(fill.fee, fill.price * fill.quantity * cfg.fee + cfg.fixed_fee)
        self.assertEqual(sell.cash, START + (sell.price - buy.price) * buy.quantity
                         - buy.fee - sell.fee)

    def test_rejected_entry_never_changes_balances(self):
        for cfg, bar, reason in [
            (Experiment(), replace(BARS[3], fill_allowed=False), "fill_unavailable"),
            (Experiment(require_liquidity=True), BARS[3], "liquidity_unknown"),
            (Experiment(), replace(BARS[3], liquidity_column=True), "liquidity_unknown"),
            (Experiment(fixed_fee=START), BARS[3], "below_lot"),
        ]:
            with self.subTest(reason=reason):
                trader = accounts(Memory(), cfg)[0]
                for prior in BARS[:3]:
                    trader.step(prior)
                self.assertIsNone(trader.step(bar))
                self.assertEqual(trader.rejected, reason)
                self.assertEqual((trader.cash, trader.quantity, trader.fills), (START, 0, 0))

    def test_failed_risk_exit_is_retried(self):
        account = Account("test", Baseline(), STANDARD)
        for bar in BARS:
            if account.pending and account.pending.reason == "drawdown":
                break
            account.step(bar)
        original = account.cash, account.quantity
        self.assertIsNone(account.step(replace(bar, fill_allowed=False)))
        self.assertEqual((account.cash, account.quantity), original)
        self.assertTrue(account.halted)
        self.assertEqual(account.pending.reason, "drawdown")
        self.assertEqual(account.step(BARS[BARS.index(bar) + 1]).order.side, "sell")
        self.assertEqual(account.quantity, 0)

    def test_rejected_stop_remains_an_exit(self):
        trader = Account("test", Baseline(), CAUTIOUS)
        for bar in BARS[5:9]:
            trader.step(bar)
        self.assertEqual(trader.pending.reason, "stop_loss")
        before = trader.cash, trader.quantity
        self.assertIsNone(trader.step(replace(BARS[9], liquidity_column=True)))
        self.assertEqual(before, (trader.cash, trader.quantity))
        self.assertEqual(trader.rejected, "liquidity_unknown")
        self.assertEqual(trader.step(BARS[10]).order.reason, "stop_loss")

    def test_invalid_settings(self):
        for bad in (dict(allocation=D(0)), dict(fee=D("NaN")), dict(slippage=D(1)),
                    dict(fixed_fee=D(-1)), dict(liquidity_fraction=D("1.01"))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Experiment(**bad)


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.db = Path(root.name) / "test.sqlite3"
        self.csv = Path(root.name) / "bars.csv"

    def query(self, sql):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(sql).fetchall()

    def test_matched_cli_and_settings_log(self):
        cmd = [sys.executable, "-m", "trading_lab", str(FIXTURE), "--market", "BTC-USD",
               "--db", str(self.db), "--position-pct", "8", "--fee-bps", "25",
               "--slippage-bps", "15", "--fixed-fee-usd", ".01"]
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        self.assertIn("matched", result.stdout)
        settings = json.loads(self.query("SELECT settings_json FROM experiments")[0][0])
        self.assertEqual(settings["allocation"], "0.08")
        self.assertEqual(settings["fee"], "0.0025")
        self.assertEqual(settings["slippage"], "0.0015")
        self.assertEqual(settings["fixed_fee"], "0.01")
        self.assertIn(("memory", "memory_veto"), self.query("SELECT strategy, outcome FROM decisions"))
        self.assertEqual(self.query("SELECT COUNT(*) FROM market_data"), [(len(BARS),)])
        self.assertEqual(self.query("PRAGMA foreign_key_check"), [])

    def test_phase1_database_still_accepts_memory_and_keeps_history(self):
        lines = FIXTURE.read_text().splitlines()
        self.csv.write_text("\n".join(lines[:10]))
        old = replay(self.csv, "BTC-USD", self.db)
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("DROP TABLE experiments; DROP TABLE decisions; DROP TABLE market_data;")
        self.csv.write_text("\n".join([lines[0], *lines[10:]]))
        replay(self.csv, "BTC-USD", self.db, old.run_id, experiment=Experiment())
        self.assertEqual(self.query("SELECT count(*) FROM results"), [(6,)])
        self.assertEqual(self.query("SELECT memory_from FROM runs ORDER BY id"), [(None,), (1,)])

    def test_unavailable_rows_are_audited_even_when_first_row_is_available(self):
        lines = FIXTURE.read_text().splitlines()
        self.csv.write_text("\n".join([lines[0]+",fill_allowed"] +
                                     [line + (",0" if i == 3 else ",1")
                                      for i, line in enumerate(lines[1:5])]))
        replay(self.csv, "BTC-USD", self.db)
        self.assertEqual(self.query("SELECT mode FROM experiments"), [("matched",)])
        self.assertEqual(self.query("SELECT outcome FROM decisions WHERE strategy='baseline'"),
                         [("fill_unavailable",)])
        self.assertEqual(self.query("SELECT COUNT(*) FROM trades"), [(0,)])
