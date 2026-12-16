"""Explicit integration tests on private development and order book data only."""
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from trading_lab import datasets, liquid
from trading_lab.gauntlet import judge, simulate
from trading_lab.registry import prepare
from trading_lab.research import Rule, execution_study
from trading_lab.verification import challenge, check_execution_study

RUNS = Path(os.environ.get("LAB_TEST_RUNS", "runs"))


class SnapshotTests(unittest.TestCase):
    def test_walk_forward_and_fitted_evidence(self):
        for symbol in datasets.CRYPTO:
            folder = RUNS / "desk/history" / symbol
            manifest = json.loads((folder / "manifest.json").read_text())
            plans, dev = prepare(folder, manifest)
            self.assertEqual(len(dev), 1096)
            self.assertEqual(len(plans), 2)
            for plan in plans:
                self.assertEqual(plan["review"]["issues"], [])
                altered = plan["candidate"] | {"slope": float("nan")}
                self.assertTrue(challenge(altered, manifest, dev)["issues"])
                folds = plan["folds"]
                self.assertEqual(len(folds), 3)
                self.assertTrue(all(a["last"] < b["first"] for a, b in zip(folds, folds[1:])))
                self.assertTrue(folds[-1]["last"] < manifest["cut"])

    def test_charges_and_multiplicity_on_development_only(self):
        folder = RUNS / "desk/history/ETH-USD"
        manifest = json.loads((folder / "manifest.json").read_text())
        plans, dev = prepare(folder, manifest)
        plan = plans[0]
        rule = Rule(**plan["candidate"]["rule"])
        base, _ = simulate(rule, dev[:600], dev[600:], "crypto")
        stress, _ = simulate(rule, dev[:600], dev[600:], "crypto", True)
        self.assertGreater(base["closes"], 0)
        self.assertLess(stress["net"], base["net"])
        with patch("trading_lab.gauntlet.probability", return_value=.01):
            result = judge(plan["candidate"], plan["review"], plan["folds"], dev[:600],
                           dev[600:], "crypto", 2)
        self.assertAlmostEqual(result["p_adjusted"], .24)
        self.assertEqual(result["status"], "rejected")

    def test_observation_mode_and_fresh_book_entry(self):
        uri = (RUNS / "liquid/paper.sqlite3").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM books WHERE market='BTC-USD' ORDER BY stamp").fetchall()
        counts = execution_study(rows)
        self.assertTrue(check_execution_study(rows, counts))
        self.assertFalse(check_execution_study(rows, counts | dict(books=0)))
        self.assertGreaterEqual(len(rows), 2, "run the liquid sampler twice at least 3 seconds apart")
        with tempfile.TemporaryDirectory() as tmp, closing(liquid.connect(Path(tmp)/"test.db")) as db:
            controls = Path(tmp)
            self.assertIsNone(liquid.release(controls, "BTC-USD"))
            self.assertEqual(db.execute("select count(*) from accounts").fetchone()[0], 0)
            # Direct unit exercise of the deterministic simulator in a disposable test database.
            config = dict(rule=vars(Rule("BTC-USD", 1, 7, 1)))
            first = rows[-2][1:]
            second = rows[-1][1:]
            with self.assertRaisesRegex(ValueError, "authority"):
                liquid.advance(db, controls, config, first, True)
            with patch("trading_lab.liquid.release", return_value=config), patch("time.time", return_value=first[1]):
                liquid.advance(db, controls, config, first, True)
            with patch("trading_lab.liquid.release", return_value=config), patch("time.time", return_value=second[1]):
                liquid.advance(db, controls, config, second, True)
                liquid.advance(db, controls, config, second, True)
            state = json.loads(db.execute("SELECT state FROM accounts").fetchone()[0])
            self.assertGreaterEqual(state["cash"], 92)
            self.assertEqual(state["last"], second[0])
            usable = (2 <= second[0] - first[1] and second[1] - first[1] <= 180
                      and first[1] // 86400 == second[1] // 86400 and second[3] * second[5] >= 16
                      and (second[3] - second[2]) / second[2] <= .005)
            self.assertEqual(db.execute("SELECT count(*) FROM log WHERE kind='buy'").fetchone()[0], int(usable))
            self.assertEqual(state["units"] > 0, usable)
