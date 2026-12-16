"""Only recorded provider observations are used for market inputs."""

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from trading_lab.dashboard import report
from trading_lab.history import observations, parse_time
from trading_lab.live import Reader, cycle, discover, retry_delay, watchlist
from trading_lab.portfolio import (Rules, assess, connect, dump, equity, exit_reason, expire_entries,
                                   facts, fill_terms,
                                   get, observe, pattern, portfolios, put, recall, unavailable_exit)

FIXTURES = Path(__file__).parent / "fixtures"
BARS = list(observations((FIXTURES / "pump_live.csv").read_text().splitlines()))
MINT = BARS[0].mint
EVENTS = json.loads((FIXTURES / "pump_excerpt.json").read_text())["events"]
RULES = Rules()


class Lab(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "paper.db"
        self.db = connect(self.path)
        self.addCleanup(lambda: self.db.close())

    def restart(self):
        self.db.close()
        self.db = connect(self.path)

    def apply(self, bars, rules=RULES):
        for bar in bars:
            self.assertTrue(observe(self.db, bar, rules))

    def state(self, name="baseline"):
        return portfolios(self.db)[name]

    def orders(self, kind, name="baseline"):
        return list(self.db.execute("SELECT * FROM journal WHERE name=? AND kind=?", (name, kind)))

    def test_restart_in_flight_and_after_fill(self):
        self.apply(BARS[:5])
        before = self.state()
        self.assertEqual(D(before["cash"]), 100)
        self.assertEqual(before["pending"][MINT]["side"], "buy")
        self.restart()
        self.assertEqual(self.state(), before)
        self.assertFalse(observe(self.db, BARS[4], RULES))
        self.apply(BARS[5:6])
        filled = self.state()
        self.assertLess(D(filled["cash"]), 100)
        self.assertGreaterEqual(D(filled["cash"]), 92)
        self.assertEqual(len(filled["positions"]), 1)
        self.assertEqual(json.loads(self.orders("buy")[0]["facts"]), facts(BARS[4]))
        self.restart()
        self.assertFalse(observe(self.db, BARS[5], RULES))
        self.assertFalse(observe(self.db, replace(BARS[5], timestamp=BARS[5].timestamp +
                                                timedelta(seconds=2)), RULES))
        self.assertEqual(len(self.orders("buy")), 1)
        self.assertEqual(self.state(), filled)

    def test_atomic_rollback_on_strategy_exception(self):
        from trading_lab.portfolio import advance
        def fail_second(db, name, *args):
            if name == "memory":
                raise RuntimeError("interrupted")
            advance(db, name, *args)
        with patch("trading_lab.portfolio.advance", side_effect=fail_second):
            with self.assertRaises(RuntimeError):
                observe(self.db, BARS[0], RULES)
        self.assertEqual(self.db.execute("SELECT count(*) FROM ticks").fetchone()[0], 0)
        self.apply(BARS[:1])
        self.assertEqual(self.db.execute("SELECT count(*) FROM curve").fetchone()[0], 3)

    def test_latency_delays_fill_and_no_missing_depth_substitution(self):
        self.apply(BARS[:6], Rules(latency=120))
        self.assertEqual(self.orders("buy"), [])
        self.assertTrue(self.state()["pending"])
        self.assertEqual(fill_terms(BARS[1], D(8), None, RULES), "no executable liquidity")
        self.assertEqual(fill_terms(BARS[0], D(8), None, Rules(participation=D(".00001"))),
                         "liquidity cap")

    def test_unknown_history_does_not_reject_or_diverge(self):
        self.apply(BARS[:6])
        self.assertIn("insufficient history", self.orders("signal", "memory")[0]["reason"])
        self.assertEqual(self.state(), self.state("memory"))
        self.assertEqual(self.orders("veto", "memory"), [])
        self.assertEqual(len(self.orders("reject")), 2)
        self.assertFalse(self.state("conservative")["positions"])

    def test_effective_costs_and_dashboard_marks(self):
        self.apply(BARS[:6])
        entry = self.orders("buy")[0]
        self.assertGreater(D(entry["price"]), BARS[5].close)
        self.assertGreater(D(entry["fee"]), RULES.fixed)
        view = report(self.db, BARS[5].timestamp.timestamp() + 125)
        self.assertTrue(all(p["stale"] for p in view["positions"]))
        self.assertEqual(view["health"]["liquid"], 3)
        self.assertEqual(view["health"]["sampled"], 1)
        self.assertEqual(len(view["curve"]), 18)
        self.assertEqual(len(view["accounts"]), 3)
        account = view["accounts"][0]
        self.assertAlmostEqual(D(account["equity"]), 100 + D(account["unrealized"]))

    def test_future_and_stale_quotes_never_trade(self):
        for seconds in (-120, 121):
            bad = replace(BARS[0], timestamp=BARS[0].timestamp + timedelta(seconds=seconds))
            with self.assertRaises(ValueError):
                observe(self.db, bad, RULES)

    def test_stop_and_trail_use_actual_marks(self):
        p = dict(entry=BARS[2].close, high=BARS[2].close, mark=BARS[3].close, opened=0)
        self.assertEqual(exit_reason(p, RULES, 1), "stop loss")
        p.update(entry=BARS[0].close)
        self.assertEqual(exit_reason(p, RULES, 1), "trailing stop")
        p.update(mark=p["high"])
        self.assertIsNone(exit_reason(p, RULES, 1))
        self.assertIn("time limit", exit_reason(p, RULES, 1800))

    def test_rejected_exit_keeps_holding_and_retries_at_observed_price(self):
        # Seed an order for an isolated fill test using the actual launch snapshot time.
        state = self.state()
        launch = parse_time(BARS[0].features["launch_as_of"]).timestamp()
        state["pending"][MINT] = dict(side="buy", time=launch, reason="test", facts={})
        with self.db:
            self.db.execute("UPDATE portfolios SET state=? WHERE name='baseline'", (dump(state),))
        self.apply(BARS[:4])
        self.assertEqual(len(self.orders("buy")), 1)
        self.assertEqual(self.state()["pending"][MINT]["reason"], "trailing stop")
        self.apply(BARS[4:5], Rules(participation=D(".00001")))
        self.assertEqual(len(self.orders("failed")), 1)
        self.assertTrue(self.state()["positions"])
        self.assertTrue(self.state()["pending"])
        self.restart()
        self.apply(BARS[5:6])
        sale = self.orders("sell")[0]
        self.assertLess(D(sale["price"]), BARS[5].close)
        self.assertNotEqual(D(sale["price"]), BARS[2].close * (1 - RULES.trail))
        self.assertEqual(self.state()["cooldown"][MINT], sale["stamp"] + 1800)
        self.assertFalse(self.state()["positions"])
        self.assertAlmostEqual(equity(self.state()), 100 + D(sale["pnl"]))

    def test_automatic_loss_record_cooldown_and_causal_memory(self):
        # Stress the documented slippage knob to move the actual entry past its stop.
        self.apply(BARS[:7], Rules(slippage=D(".08")))
        sale = self.orders("sell")[0]
        self.assertEqual(sale["reason"], "stop loss")
        self.assertLess(D(sale["pnl"]), 0)
        self.assertEqual(json.loads(sale["facts"]), facts(BARS[4]))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM losses").fetchone()[0], 2)
        candidate = EVENTS["events"][0]["mint"]
        for cutoff, expected in [(sale["stamp"], "0 losses"), (sale["stamp"] + 1, "1 loss")]:
            blocked, reason = recall(self.db, candidate, cutoff, facts(BARS[4]))
            self.assertFalse(blocked)
            self.assertIn(expected, reason)
            self.assertIn("insufficient", reason)
        self.restart()
        self.apply(BARS[7:])
        self.assertGreater(BARS[7].close, BARS[6].close)
        self.assertFalse(self.state()["pending"])
        self.assertEqual(len(self.orders("buy")), 1)
        self.assertEqual(self.state()["closed"], 1)

    def test_memory_thresholds_and_no_fabricated_features(self):
        current = pattern(facts(BARS[4]))
        self.assertNotIn("top10_share", current)
        self.assertIn("insufficient", assess(current, 0, 0)[1])
        self.assertIn("low observed", assess(current, 3, 0)[1])
        self.assertFalse(assess(current, 2, 2)[0])
        self.assertTrue(assess(current, 3, 2)[0])
        self.assertIn("mixed", assess(current, 4, 2)[1])

    def test_followups_observe_trade_time_and_leave_missing_data_null(self):
        self.apply(BARS[:7])
        self.assertIsNone(self.orders("reject")[0]["after_5m"])
        self.apply(BARS[7:])
        rejected = self.orders("reject")[0]
        self.assertEqual(D(rejected["after_5m"]), BARS[7].close)
        self.assertIsNone(rejected["after_30m"])

    def test_expiry_without_another_quote_keeps_cash(self):
        self.apply(BARS[:5])
        expire_entries(self.db, BARS[4].timestamp.timestamp() + 181)
        self.assertFalse(self.state()["pending"])
        self.assertEqual(D(self.state()["cash"]), 100)
        self.assertIsNone(self.orders("failed")[0]["price"])

    def test_memory_veto_only_changes_entry(self):
        self.apply(BARS[:4])
        with patch("trading_lab.portfolio.recall", return_value=(True, "veto test")):
            self.apply(BARS[4:5])
        self.assertIn(MINT, self.state()["pending"])
        self.assertNotIn(MINT, self.state("memory")["pending"])
        self.assertEqual(len(self.orders("veto", "memory")), 1)
        self.assertTrue(report(self.db, BARS[4].timestamp.timestamp())["vetoes"])

    def test_no_quote_leaves_exit_pending_with_unpriced_failure(self):
        self.apply(BARS[:6], Rules(slippage=D(".08")))
        locked = self.state()
        now = BARS[6].timestamp.timestamp()
        unavailable_exit(self.db, MINT, now, "missing quote")
        self.restart()
        self.assertEqual(self.state(), locked)
        self.assertIsNone(self.orders("failed")[0]["price"])
        self.assertIn("stop loss", self.orders("failed")[0]["reason"])
        self.assertEqual(self.orders("sell"), [])

    def test_invalid_config(self):
        for settings in ({"allocation": D(0)}, {"stop": D("NaN")}, {"latency": -1},
                         {"trail": D("1.1")}, {"cooldown": 1799}, {"fee": D(1)}):
            with self.assertRaises(ValueError):
                Rules(**settings)


class FeedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = connect(Path(tmp.name) / "lab.db")
        self.addCleanup(self.db.close)

    def test_cursor_and_launch_deduplication(self):
        stamp = parse_time(EVENTS["as_of"]).timestamp()
        with patch("trading_lab.live.time.time", return_value=stamp):
            discover(self.db, lambda url: EVENTS)
            def page(url):
                self.assertIn("since=" + str(EVENTS["next_since"]), url)
                return EVENTS
            discover(self.db, page)
            self.assertEqual(get(self.db, "seen"), 2)
            chosen = watchlist(self.db, stamp, 1)
            self.assertEqual(len(chosen), 1)
            self.assertEqual(watchlist(self.db, stamp + 60, 1), chosen)

    def test_no_paid_fallback_and_persistent_backoff(self):
        for code in (402, 429):
            with self.subTest(code=code):
                with self.db:
                    put(self.db, "pump_blocked", 0)
                    put(self.db, "pump_next", 0)
                err = HTTPError("https://pumpdata.fun", code, "stop", {"Retry-After": "420"}, None)
                with patch("trading_lab.live.read_json", side_effect=err) as request:
                    with self.assertRaises(HTTPError):
                        Reader(self.db).fetch("https://pumpdata.fun/events/since.json")
                    with self.assertRaisesRegex(ValueError, "backoff"):
                        Reader(self.db).fetch("https://pumpdata.fun/events/since.json")
                    self.assertEqual(request.call_count, 1)
                self.assertGreaterEqual(retry_delay(err, 0, 0), 420)

    def test_outage_is_reported_and_portfolios_survive(self):
        before = portfolios(self.db)
        def outage(url):
            raise TimeoutError("unreachable")
        with patch("builtins.print"):
            result = cycle(self.db, outage, RULES, 3)
        self.assertEqual(result["errors"], 1)
        self.assertEqual(result["accepted"], 0)
        self.assertEqual(portfolios(self.db), before)
        self.assertIsNone(get(self.db, "last_observation"))
        self.assertTrue(report(self.db, 10000)["incidents"])
