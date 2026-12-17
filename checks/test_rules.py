import unittest
import numpy as np
from lab6.market import load,features,EMBARGO,LOOKBACK,ASSETS,SCENARIOS
from lab6.plan import grid, folds,TRIALS
from lab6.replay import environment, decisions
from lab6.run import inner
from lab6.stats import holm,compare


class Rules(unittest.TestCase):
    def test_parameters(self):
        self.assertEqual(len(grid()),92)
        self.assertEqual(len(grid(True)),66)
        self.assertEqual(len(set(x["id"] for x in grid()+grid(True))),TRIALS)
        for s in ASSETS:
            self.assertEqual([sum(p["symbol"]==s and p["family"]==f for p in grid()) for f in "ABC"],[6,12,12])

    def test_timing(self):
        for year,n,a,b in folds():
            self.assertEqual(a-n,EMBARGO)
            for train,start,end in inner(n):
                self.assertTrue(train+LOOKBACK+26<start<end<=n)
        self.assertEqual(SCENARIOS["delay"][1],SCENARIOS["base"][1]+1)

    def test_truncation(self):
        table = load()[:,:4000]
        short = features(table[0,:3000])
        fs = environment(table,2200)
        for key in short:
            np.testing.assert_allclose(short[key],fs[0][key][:3000],equal_nan=True)
        for p in grid()[:6]:
            for t,a,scale in decisions(p,fs,2200):
                self.assertLessEqual(scale,1.)
                self.assertGreater(scale,0.)

    def test_adjustment_and_sparse_inference(self):
        self.assertEqual(holm([0.,1.]),[0.,1.])
        self.assertEqual(compare(np.zeros((139,3)))[0],1)
        self.assertGreaterEqual(holm([.01,.05])[0],.01)
