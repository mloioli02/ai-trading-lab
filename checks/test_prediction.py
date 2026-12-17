import unittest
import numpy as np
from lab6.market import load,side,EMBARGO
from lab6.plan import grid,folds
from lab6.predict import ev,outcomes,partition,fit,FEATURES,calibration
from lab6.replay import environment


class Prediction(unittest.TestCase):
    def test_signed_ev_and_costs(self):
        self.assertAlmostEqual(ev(.5,.01,.0002),.0051)
        self.assertAlmostEqual(ev(.5,.01,-.012),-.001)
        table = load()[0]
        y = outcomes(table,6)
        buy,sell = side(1)
        self.assertAlmostEqual(y[0],table[8,0]*sell/(table[2,0]*buy)-1)
        self.assertTrue(np.isnan(y[-8:]).all())

    def test_training_only_and_calibration(self):
        table = load()[:,:10000]
        year,n,start,end = next(folds())
        f = environment(table,n)[0]
        x = np.column_stack([f[k] for k in FEATURES])
        y = outcomes(table[0],6)
        test = grid(True)[0]
        a,metrics,memory = fit(test,x,y,n,start,9900)
        self.assertLess(metrics["train_last"]+EMBARGO,metrics["cal_first"])
        self.assertLess(metrics["cal_last"]+EMBARGO,metrics["test_first"])
        self.assertEqual(sum(v[0] for v in metrics["reliability"]),metrics["available_labels"])
        self.assertTrue(0<=metrics["brier"]<=1)
        altered = y.copy()
        altered[start:9900] = y[start:9900][::-1]
        b,_,other = fit(test,x,altered,n,start,9900)
        np.testing.assert_array_equal(a,b)
        np.testing.assert_allclose(memory[:,:5],other[:,:5])
