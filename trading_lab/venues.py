"""Read-only, prospective L1 observations. Never forward Kraken data to execution."""
import math
import time
from http.client import HTTPException
from .datasets import CRYPTO
from .probe import BASE
from .live import retry_delay

KRAKEN = "https://api.kraken.com/0/public/"
ERRORS = (OSError, HTTPException, ValueError, KeyError, TypeError, IndexError, StopIteration, OverflowError)


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS venues(venue TEXT, market TEXT, received REAL, stamp REAL,
          latency_ms REAL, age REAL, bid REAL, ask REAL, bid_size REAL, ask_size REAL,
          spread REAL, imbalance REAL, problem TEXT, PRIMARY KEY(venue,market,received));
        CREATE INDEX IF NOT EXISTS venue_time ON venues(received);
        CREATE TABLE IF NOT EXISTS volumes(venue TEXT, market TEXT, received REAL, base_24h REAL);
        CREATE INDEX IF NOT EXISTS volume_history ON volumes(venue,market,received);
        CREATE TABLE IF NOT EXISTS pauses(venue TEXT PRIMARY KEY, until REAL);
    """)


def capture(db, venue, market, start, tick=None, problem=None):
    now = time.time()
    values = [None]*8
    if tick:
        stamp, now, bid, ask, bs, size = tick
        if not all(math.isfinite(x) for x in tick) or min(bid,ask,bs,size)<=0 or bid>=ask:
            problem = "invalid book"
        else:
            values = [stamp,now-stamp,bid,ask,bs,size,(ask-bid)/bid,(bs-size)/(bs+size)]
            if not 0 <= now-stamp <= 15:
                problem = "stale or future"
    stamp,age,*book = values
    with db:
        db.execute("INSERT OR IGNORE INTO venues VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (venue,market,now,stamp,max(0,now-start)*1000,age,*book,problem))


def kraken(payload):
    if payload["error"]:
        raise ValueError(str(payload["error"])[:120])
    item = next(iter(payload["result"].values()))
    bid,bs,bt = map(float,item["bids"][0])
    ask,size,at = map(float,item["asks"][0])
    if max(at,bt)>time.time():
        raise ValueError("future side timestamp")
    return min(at,bt),time.time(),bid,ask,bs,size


def monitor(db, fetch):
    for venue in ("kraken","coinbase"):
        if db.execute("SELECT 1 FROM pauses WHERE venue=? AND until>?",(venue,time.time())).fetchone():
            continue
        if venue=="coinbase" and db.execute("SELECT 1 FROM cooldown WHERE until>?",(time.time(),)).fetchone():
            continue
        for market in CRYPTO:
            pair = market.replace("-","").replace("BTC","XBT")
            start = time.time()
            phase = "depth"
            try:
                if venue=="kraken":
                    tick = kraken(fetch(KRAKEN+"Depth?pair="+pair+"&count=1"))
                    capture(db,venue,market,start,tick)
                    time.sleep(1.1)
                phase = "volume"
                if not db.execute("SELECT 1 FROM volumes WHERE venue=? AND market=? AND received>?",
                                  (venue,market,start-900)).fetchone():
                    if venue=="kraken":
                        payload = fetch(KRAKEN+"Ticker?pair="+pair)
                        if payload["error"]:
                            raise ValueError("Kraken ticker error")
                        volume = float(next(iter(payload["result"].values()))["v"][1])
                    else:
                        volume = float(fetch(BASE+market+"/stats")["volume"])
                    if math.isfinite(volume) and volume>0:
                        with db:
                            db.execute("INSERT INTO volumes VALUES(?,?,?,?)",(venue,market,time.time(),volume))
                    time.sleep(1.1 if venue=="kraken" else .5)
            except ERRORS as exc:
                if phase=="depth":
                    capture(db,venue,market,start,problem=str(exc)[:120])
                with db:
                    db.execute("INSERT OR REPLACE INTO pauses VALUES(?,?)",
                               (venue,time.time()+retry_delay(exc,time.time(),0)))
                break
    with db:
        db.execute("DELETE FROM venues WHERE received<?",(time.time()-86400*100,))
        db.execute("DELETE FROM volumes WHERE received<?",(time.time()-86400*100,))
