import unittest
from decimal import Decimal
from pathlib import Path

from trading_lab.engine import CAUTIOUS, FEE, LOT, STANDARD, START, Account, Limits, accounts
from trading_lab.history import observations
from trading_lab.strategies import Baseline, Conservative, Memory

FIXTURE = Path(__file__).parent / "fixtures" / "coinbase_btc_usd.csv"
BARS = list(observations(FIXTURE.read_text().splitlines()))


class StrategyTests(unittest.TestCase):
    def test_independent_accounts(self):
        traders = accounts(Memory())
        self.assertEqual([a.name for a in traders], ["baseline", "memory", "conservative"])
        for trader in traders:
            self.assertEqual(trader.cash, Decimal("100.00"))
            self.assertEqual(trader.quantity, 0)
            self.assertIsNone(trader.pending)
        for bar in BARS[:4]:
            traders[0].step(bar)
        self.assertLess(traders[0].cash, START)
        self.assertEqual([a.cash for a in traders[1:]], [START, START])

    def test_entry_confirmation(self):
        baseline, cautious = Baseline(), Conservative()
        self.assertEqual([baseline.wants_position(b.close) for b in BARS[:3]], [False, False, True])
        self.assertEqual(
            [cautious.wants_position(b.close) for b in BARS[:5]],
            [False, False, False, False, True],
        )
        for bar in BARS[5:8]:
            self.assertTrue(cautious.wants_position(bar.close))
        self.assertFalse(cautious.wants_position(BARS[8].close))

    def test_memory_labels_only_completed_post_fill_moves(self):
        model = Memory()
        for bar in BARS[:3]:
            self.assertFalse(model.wants_position(bar.close))
        self.assertEqual(sum(map(sum, model.counts.values())), 0)
        self.assertFalse(model.wants_position(BARS[3].close))
        self.assertEqual(model.counts["down"], [0, 1])
        self.assertFalse(model.wants_position(BARS[4].close))
        self.assertEqual(model.counts["up"], [0, 1])
        self.assertTrue(model.wants_position(BARS[5].close))
        self.assertEqual(model.counts["up"], [0, 2])
        self.assertEqual(Memory().counts["up"], [0, 0])


class RiskTests(unittest.TestCase):
    def test_duplicate_bar_cannot_fill_pending_order(self):
        account = Account("test", Baseline(), STANDARD)
        for bar in BARS[:3]:
            account.step(bar)
        with self.assertRaisesRegex(ValueError, "strictly increase"):
            account.step(BARS[2])
        self.assertEqual(account.cash, START)
        self.assertEqual(account.step(BARS[3]).order.side, "buy")

    def test_reject_unsafe_limits(self):
        for value in ("0", "-1", "1.1", "NaN", "Infinity"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Limits(Decimal(value), STANDARD.stop_loss, STANDARD.drawdown)

    def test_caps_include_fees_and_round_down_to_lot(self):
        for limits in (STANDARD, CAUTIOUS):
            account = Account("test", Baseline(), limits)
            for bar in BARS[:4]:
                fill = account.step(bar)
            cost = fill.quantity * fill.observation.close
            self.assertEqual(fill.fee, cost * FEE)
            self.assertEqual(account.cash, START - cost - fill.fee)
            self.assertEqual(account.quantity % LOT, 0)
            self.assertLessEqual(cost + fill.fee, START * limits.allocation)
            self.assertLess(START * limits.allocation - cost - fill.fee,
                            LOT * fill.observation.close * (1 + FEE))

    def test_stop_takes_precedence_and_fills_at_next_observation(self):
        # The Jan 27 drop crosses the 3% stop and also reverses momentum.
        account = Account("test", Baseline(), CAUTIOUS)
        for bar in BARS[5:8]:
            entry = account.step(bar)
        self.assertEqual(entry.order.side, "buy")
        self.assertIsNone(account.step(BARS[8]))
        self.assertEqual(account.pending.reason, "stop_loss")
        exit_fill = account.step(BARS[9])
        self.assertEqual(exit_fill.order.signal_time, BARS[8].timestamp)
        self.assertEqual(exit_fill.observation, BARS[9])
        self.assertEqual(account.cash, entry.cash + entry.quantity * BARS[9].close - exit_fill.fee)
        self.assertEqual(account.quantity, 0)
        self.assertFalse(account.halted)

    def test_peak_drawdown_latches_and_blocks_reentry(self):
        account = Account("test", Baseline(), STANDARD)
        trades = [fill for bar in BARS if (fill := account.step(bar))]
        self.assertTrue(account.halted)
        self.assertEqual(trades[-1].order.reason, "drawdown")
        self.assertLess(trades[-1].observation.timestamp, BARS[-1].timestamp)
        self.assertGreater(account.peak, START)
        self.assertIsNone(account.pending)
        self.assertEqual(account.quantity, 0)

    def test_long_only_no_stacking_or_overspending(self):
        for account in accounts(Memory()):
            sides = []
            for bar in BARS:
                fill = account.step(bar)
                if fill:
                    sides.append(fill.order.side)
                    self.assertLess(fill.order.signal_time, bar.timestamp)
                self.assertGreaterEqual(account.cash, 0)
                self.assertGreaterEqual(account.quantity, 0)
            self.assertTrue(sides)
            self.assertEqual(sides, ["buy", "sell"] * (len(sides) // 2))
