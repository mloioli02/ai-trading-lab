import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from trading_lab import survival, portfolio, liquid, venues
from tests.test_live import BARS, MINT, RULES


class Field(unittest.TestCase):
    def test_unknown_is_not_stranded(self):
        self.assertEqual(survival.classify(None,None,RULES)[0],"unknown exitability")
        self.assertEqual(survival.classify(BARS[1],1,RULES,True)[0],"unknown exitability")

    def test_no_model_effect(self):
        with tempfile.TemporaryDirectory() as tmp, closing(portfolio.connect(Path(tmp)/"b")) as db:
            for bar in BARS[:6]:
                portfolio.observe(db,bar,RULES)
                state = portfolio.portfolios(db)
                survival.note(db,MINT,bar.timestamp.timestamp(),bar,RULES)
                self.assertEqual(portfolio.portfolios(db),state)
            anchor = db.execute("SELECT stamp FROM cohort").fetchone()[0]
            survival.note(db,MINT,anchor+901,None,RULES,"offline",True)
            self.assertEqual(db.execute("SELECT status FROM horizons WHERE seconds=900").fetchone()[0],
                             "provider outage")
            survival.due(db,anchor+2200,[])
            self.assertEqual(db.execute("SELECT status FROM horizons WHERE seconds=1800").fetchone()[0],
                             "unknown exitability")

    def test_venue_failure_separation(self):
        with tempfile.TemporaryDirectory() as tmp, closing(liquid.connect(Path(tmp)/"l")) as db:
            venues.capture(db,"kraken","BTC-USD",0,problem="outage")
            self.assertFalse(db.execute("SELECT * FROM books").fetchall())
            self.assertEqual(db.execute("SELECT venue FROM venues").fetchone()[0],"kraken")

    def test_unavailable_monitor_retention(self):
        with tempfile.TemporaryDirectory() as tmp, closing(liquid.connect(Path(tmp)/"l")) as db:
            def outage(url):
                raise TimeoutError("offline")
            venues.monitor(db,outage)
            venues.monitor(db,outage)
            self.assertEqual(db.execute("SELECT count(*) FROM pauses").fetchone()[0],2)
