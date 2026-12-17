"""Use actual archive gaps to exercise execution failures without modifying a quote."""
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from lab6.archive import immutable, sha
from lab6.market import load, EMBARGO
from lab6.replay import environment, simulate


class Recovery(unittest.TestCase):
    def test_real_gap_retries_delayed_exit_and_blocks_entry(self):
        table = load()
        gap = int(np.flatnonzero(np.isnan(table[0,:,0]))[0])
        a = gap//24*24
        features = environment(table, a-EMBARGO)
        _, trades, status = simulate(table, features, [(gap-8,0,1.)], a, a+24, 6, "base")
        # Both missing hours and the following hour without a turnover estimate block sales.
        self.assertEqual(status["retries"], 3)
        self.assertEqual(trades[0][-1], 9)
        _, trades, status = simulate(table, features, [(gap-2,0,1.)], a, a+24, 6, "base")
        self.assertEqual(status["missed"], 1)
        self.assertFalse(trades)

    def test_manifest_provenance_and_immutability(self):
        report = Path("reports/historical.md").read_text()
        with tempfile.TemporaryDirectory() as d:
            for name in ("rules", "models"):
                path = Path(d)/name
                data = Path(f"reports/{name}-manifest.json").read_bytes()
                self.assertIn(sha(data), report)
                manifest = json.loads(data)
                for key,value in manifest["inputs"].items():
                    self.assertEqual(sha(Path(f"runs/phase6/{key}.csv").read_bytes()),value)
                immutable(path, data)
                with self.assertRaises(ValueError):
                    immutable(path, b"changed")
