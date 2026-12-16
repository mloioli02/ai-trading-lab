"""Offline checks. Price series use the repository's recorded public observations."""
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from trading_lab import datasets, liquid, wall
from trading_lab.brief import compose
from trading_lab.dashboard import report
from trading_lab.desk import review
from trading_lab.gauntlet import probability
from trading_lab.history import observations
from trading_lab.portfolio import Rules, connect, observe, portfolios
from trading_lab.registry import authorize, digest, qualify, record, registry, run_studies
from trading_lab.research import Rule
from trading_lab.verification import STANDARDS, challenge
from tests.test_live import BARS, FIXTURES

BTC = list(observations((FIXTURES / "coinbase_btc_usd.csv").read_text().splitlines()))
NOW = datetime(2026, 12, 16, 12, tzinfo=UTC)


class Workspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = registry(self.root / "registry.sqlite3")
        self.addCleanup(self.db.close)
        self.controls = self.root / "operator"
        self.controls.mkdir()
        self.legacy = self.root / "original.sqlite3"
        self.market = self.root / "liquid.sqlite3"


class WallTests(Workspace):
    def test_no_bypass_for_missing_or_bad_inputs(self):
        params = dict(side="buy", amount=8, cash=100, exposure=0, opening=100,
                      depth=16, age=15, spread=.001)
        self.assertIsNone(wall.check(**params))
        for changed in (dict(depth=15), dict(age=16), dict(age=-.1), dict(cash=98),
                        dict(amount=11), dict(kill=True), dict(exposure=1),
                        dict(depth=float("nan")), dict(spread=.01), dict(side="short")):
            self.assertIsNotNone(wall.check(**(params | changed)))
        self.assertEqual(wall.exit_required(98, 4, 100), "daily loss limit")
        self.assertEqual(wall.exit_required(100, 11, 100), "exposure limit")

    def test_risk_reducing_exit_still_requires_depth(self):
        self.assertIsNone(wall.check("sell", 8, 89, 8, 100, 16, 0, .001))
        self.assertIsNotNone(wall.check("sell", 8, 89, 8, 100, 15, 0, .001))

    def test_stop_freezes_benchmarks_and_survives_restart(self):
        with patch.dict(os.environ, LAB_CONTROLS=str(self.controls)):
            with closing(connect(self.legacy)) as db:
                for bar in BARS[:5]:
                    observe(db, bar, Rules())
                before = portfolios(db)
            (self.controls / "STOP").touch()
            with closing(connect(self.legacy)) as db:
                with self.assertRaisesRegex(ValueError, "operator stop"):
                    observe(db, BARS[5], Rules())
                self.assertEqual(before, portfolios(db))
                self.assertIn("Operator stop", str(report(db, NOW.timestamp())["health"]["alerts"]))
                self.assertTrue(wall.stopped(self.root / "absent"))

    def test_invalid_release_has_no_authority(self):
        self.assertIsNone(liquid.release(self.controls, "BTC-USD"))
        file = self.controls / "BTC-USD-v1.json"
        rule = dict(market="BTC-USD", lookback=7, version=1, direction=1, lag=2, risk=1)
        file.write_text(json.dumps(dict(rule=rule, fingerprint=digest(rule), trial="f"*64, approved="")))
        with self.assertRaises(ValueError):
            liquid.release(self.controls, "BTC-USD")

    def test_book_must_be_verified(self):
        with self.assertRaises(ValueError):
            liquid.book(dict(time=NOW.isoformat(), auction_mode=True), NOW.timestamp())
        with self.assertRaises(ValueError):
            liquid.book(dict(time=NOW.replace(tzinfo=None).isoformat()), NOW.timestamp())

    def test_outage_backoff_and_no_accounts(self):
        with closing(liquid.connect(self.market)) as db, patch("time.sleep"):
            with patch("trading_lab.liquid.read_json", side_effect=TimeoutError()) as fetch:
                liquid.poll(db, self.controls, {}, fetch)
                liquid.poll(db, self.controls, {}, fetch)
                self.assertEqual(fetch.call_count, 1)
            self.assertEqual(db.execute("SELECT count(*) FROM accounts").fetchone()[0], 0)


class Trials(Workspace):
    def test_chronology_and_hash_fail_closed(self):
        with self.assertRaises(ValueError):
            datasets.fetch_days("DOGE-USD", datasets.START, datasets.END)
        with self.assertRaises(ValueError):
            datasets.fetch_days("BTC-USD", datasets.START, datasets.END, fetch=lambda _: [])
        with self.assertRaises(ValueError):
            datasets.fetch_days("BTC-USD", datasets.START, datetime.now(UTC).date() + datasets.DAY)
        (self.root / "development.json").write_text("[]")
        with self.assertRaisesRegex(ValueError, "digest"):
            datasets.load(self.root, {"development": {}}, "development")
        self.assertNotEqual(digest(["a", "b"]), digest(["b", "a"]))

    def test_no_future_signal_access_and_independent_review(self):
        rule = Rule("BTC-USD", 1, 7, 1)
        self.assertEqual(rule.wants_long(BTC), BTC[-1].close > BTC[-8].close)
        manifest = {"symbol": "BTC-USD", "kind": "crypto"}
        with patch("trading_lab.verification.inspect_data", return_value=len(BTC)):
            altered = {"rule": vars(rule) | dict(lag=0, lookback=9)}
            issues = challenge(altered, manifest, BTC)["issues"]
            self.assertEqual(len(issues), 2)

    def test_different_calendar_and_trade_requirements(self):
        self.assertNotEqual(STANDARDS["stock"], STANDARDS["crypto"])
        self.assertNotEqual(STANDARDS["etf"], STANDARDS["stock"])

    def test_significance_and_forward_gate(self):
        self.assertEqual(probability([], 10), 1)
        self.assertEqual(probability([0.] * 365, 14), 1)
        # Statistical controls only. No generated prices or fills.
        sample = [1., 2., -1.] * 100
        p = probability(sample, 10, 199)
        self.assertEqual(p, probability(sample, 10, 199))
        self.assertGreater(p, 0.)
        self.assertLess(p, .05)
        self.assertTrue(qualify(dict(review=dict(issues=[]), folds=[])))

    def test_permanent_registration_and_rejected_release(self):
        plan = {"candidate": {"rule": {"market": "BTC-USD"}}}
        record(self.db, "BTC-USD", plan, dict(status="rejected", reasons=["insufficient"]))
        for statement in ["UPDATE decisions SET symbol='ETH-USD'", "DELETE FROM decisions"]:
            with self.assertRaises(sqlite3.IntegrityError), self.db:
                self.db.execute(statement)
        with self.assertRaises(sqlite3.IntegrityError):
            record(self.db, "BTC-USD", plan, dict(status="accepted"))
        with self.assertRaisesRegex(ValueError, "trial-specific"):
            authorize(self.root, self.controls, digest(plan), "yes")
        with self.assertRaisesRegex(ValueError, "no accepted"):
            authorize(self.root, self.controls, digest(plan), "APPROVE " + digest(plan))
        self.assertFalse(list(self.controls.iterdir()))

    def test_interrupted_seal_never_reopens(self):
        base = self.root / "history/BTC-USD"
        base.mkdir(parents=True)
        (base / "manifest.json").write_text("{}")
        with self.db:
            self.db.execute("INSERT INTO studies(symbol,plans) VALUES('BTC-USD','[{}]')")
        with patch("trading_lab.registry.load") as load:
            run_studies(self.db, base.parent)
            run_studies(self.db, base.parent)
            load.assert_not_called()
        outcomes = self.db.execute("SELECT result FROM decisions").fetchall()
        self.assertEqual(len(outcomes), 1)
        self.assertIn("interrupted", outcomes[0][0])

    def test_bad_manifest_cannot_enter_validation(self):
        base = self.root / "history/ETH-USD"
        base.mkdir(parents=True)
        (base / "manifest.json").write_text('{"symbol":"BTC-USD"}')
        run_studies(self.db, base.parent)
        self.assertEqual(self.db.execute("SELECT kind FROM events").fetchone()[0], "quality rejection")
        self.assertEqual(self.db.execute("SELECT count(*) FROM studies").fetchone()[0], 0)


class NightShift(Workspace):
    def test_catchup_and_restart_do_not_rewrite_briefs(self):
        for offset in (0, 0, 2):
            review(self.db, self.root, self.legacy, self.market, NOW + timedelta(days=offset), False)
        days = list(self.db.execute("SELECT day FROM briefs ORDER BY day"))
        self.assertEqual([x[0] for x in days], ["2026-12-15", "2026-12-16", "2026-12-17"])
        self.assertFalse(self.legacy.exists())
        self.assertFalse(self.market.exists())
        text = (self.root / "briefs/latest.txt").read_text()
        self.assertIn("data unavailable", text)
        self.assertNotIn("$100", text)

    def test_utc_boundary_not_early(self):
        midnight = NOW.replace(hour=0)
        review(self.db, self.root, self.legacy, self.market, midnight, False)
        self.assertEqual(self.db.execute("SELECT max(day) FROM briefs").fetchone()[0], "2026-12-14")
        review(self.db, self.root, self.legacy, self.market, midnight + timedelta(minutes=5), False)
        self.assertEqual(self.db.execute("SELECT max(day) FROM briefs").fetchone()[0], "2026-12-15")

    def test_report_symlink_is_not_followed(self):
        (self.root / "latest.txt").symlink_to(self.root / "registry.sqlite3")
        with closing(connect(self.legacy)) as db, patch.dict(os.environ, LAB_BRIEFS=str(self.root)):
            self.assertIn("No completed", report(db, NOW.timestamp())["brief"])

    def test_read_only_review_and_dashboard(self):
        with closing(connect(self.legacy)) as db:
            for bar in BARS[:7]:
                observe(db, bar, Rules())
            before = portfolios(db)
            text = compose(self.db, self.legacy, self.market, BARS[0].timestamp.date())
            self.assertIn("rejections", text)
            self.assertIn("missing-depth", text)
            self.assertNotIn("4. ", text)
            self.assertEqual(before, portfolios(db))
            (self.root / "latest.txt").write_text(text)
            with patch.dict(os.environ, LAB_BRIEFS=str(self.root)):
                self.assertEqual(report(db, NOW.timestamp())["brief"], text)
