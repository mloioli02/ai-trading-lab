import json
import unittest
from pathlib import Path
import numpy as np
from lab6.archive import ROOT, START, END, quality, normalize
from lab6.market import side, passive, matched, eligible, load, year_index


class History(unittest.TestCase):
    def test_units(self):
        self.assertEqual(normalize(START*1000,2022), (START,1000))
        self.assertEqual(normalize(1735689600000000,2025), (1735689600,1000000))
        with self.assertRaises(ValueError):
            normalize(1735689600000,2025)

    def test_order_and_gaps(self):
        with self.assertRaises(ValueError):
            quality([START, START])
        dates = list(range(START,END,3600))
        self.assertEqual(quality(dates[1:]), [START])

    def test_true_archive_and_hold_costs(self):
        table = load()
        start, end = year_index(2024), year_index(2025)
        for rows in table:
            path, failed, stranded = passive(rows,start,end)
            self.assertFalse(stranded or failed)
            buy, sell = side(1)
            self.assertAlmostEqual(path[-1],rows[end-1,0]*sell/(rows[start+1,0]*buy))
            self.assertTrue(np.all(matched(path,0)==1))
            self.assertFalse(eligible(rows,start,4))
            self.assertFalse(eligible(rows,start,1e20))
            self.assertGreater(side(4)[0],buy)
            self.assertLess(side(4)[1],sell)

    def test_integrity(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"quality.json").write_bytes((ROOT/"quality.json").read_bytes())
            (root/"BTCUSDT.csv").write_bytes(b"")
            with self.assertRaisesRegex(ValueError,"changed"):
                load(root)
