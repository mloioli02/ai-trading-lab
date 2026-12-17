import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from deploy.snapshot import create, restore, validate
from trading_lab import liquid, registry, portfolio
from tests.test_live import BARS


class Recovery(unittest.TestCase):
    def test_three_databases_and_corrupt_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "state/live.sqlite3"
            with closing(portfolio.connect(path)) as bench, closing(
                    liquid.connect(root/"liquid-state/paper.sqlite3")) as books, closing(
                    registry.registry(root/"desk-state/registry.sqlite3")) as desk:
                portfolio.observe(bench, BARS[0], portfolio.Rules())
                registry.event(desk, "verification", "test")
                with books:
                    liquid.log(books, "BTC-USD", None, "test", "recovery")
                snapshot = create(root)
                validate(snapshot)
                portfolio.observe(bench, BARS[1], portfolio.Rules())
            rollback = restore(root, snapshot)
            for file, table, count in [(path, "ticks", 1), (rollback/"state/live.sqlite3", "ticks", 2),
                                       (root/"desk-state/registry.sqlite3", "events", 1),
                                       (root/"liquid-state/paper.sqlite3", "log", 1)]:
                with closing(sqlite3.connect(file)) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0], count)
            (snapshot/"state/live.sqlite3").write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                restore(root, snapshot)
