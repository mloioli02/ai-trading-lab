"""Control-plane tests without synthetic quotes or orders."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from trading_lab import shadow


def abstain(market, tick):
    return None


class Shadow(unittest.TestCase):
    def test_no_qualifiers_no_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"absent"
            self.assertEqual(shadow.start(path), "NO STRATEGY QUALIFIED.")
            self.assertFalse(path.exists())
            with self.assertRaises(ValueError):
                shadow.verified("DT001")

    def test_review_needs_elapsed_time_and_closes(self):
        day = 86400
        for days, n in [(59, 100), (100, 49)]:
            self.assertEqual(shadow.review(days*day, n), "collecting")
        for days, n in [(60, 50), (89, 100), (90, 99)]:
            self.assertEqual(shadow.review(days*day, n), "initial review due")
        self.assertEqual(shadow.review(90*day, 100), "stronger review due")

    def test_ledger_freeze_and_restart(self):
        spec = dict(id="test", features=["none"], parameters={"test": True},
                    costs=shadow.COSTS.copy(), weights_or_schedule="none",
                    commit="test-only", manifest="fixture", market="BTC-USD")
        seal = shadow.fingerprint(spec, abstain)
        with tempfile.TemporaryDirectory() as d, patch.dict(shadow.RELEASES,
                test=(spec, abstain, seal)), patch.object(shadow, "evidence",
                return_value={"qualified":["test"]}):
            path = Path(d)/"test"
            with closing(sqlite3.connect(path)) as db:
                shadow.enroll(db, "test")
                before = db.execute("SELECT * FROM shadows").fetchall()
            shadow.start(path)
            with closing(sqlite3.connect(path)) as db, db:
                self.assertEqual(db.execute("SELECT * FROM shadows").fetchall(), before)
                db.execute("UPDATE shadows SET spec='changed'")
            with self.assertRaisesRegex(ValueError, "immutable"):
                shadow.start(path)
            for field in ("weights_or_schedule", "parameters", "features", "commit", "manifest", "costs"):
                with patch.dict(spec, {field:"changed"}), self.assertRaises(ValueError):
                    shadow.start(path)

    def test_unverified_evidence_alone_cannot_enroll(self):
        with patch.object(shadow, "evidence", return_value={"qualified":["unknown"]}):
            with self.assertRaises(ValueError):
                shadow.start(Path("absent"))
