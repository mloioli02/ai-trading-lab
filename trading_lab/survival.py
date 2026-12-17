"""Prospective Pump.fun exitability, isolated from the decision path."""
from decimal import Decimal as D
from .history import parse_time
from .portfolio import dump, facts, fill_terms, portfolios

HORIZONS = (300,900,1800)
SCHEMA = """
CREATE TABLE IF NOT EXISTS considered(mint TEXT PRIMARY KEY, born REAL, scanned REAL, launch TEXT);
CREATE TABLE IF NOT EXISTS availability(mint TEXT, stamp REAL, error TEXT, provider TEXT,
    PRIMARY KEY(mint,stamp));
CREATE TABLE IF NOT EXISTS cohort(mint TEXT PRIMARY KEY, stamp REAL, price TEXT, facts TEXT,
    decision TEXT, memory_veto INTEGER, units TEXT);
CREATE TABLE IF NOT EXISTS horizons(mint TEXT, anchor REAL, seconds INTEGER, status TEXT,
    stamp REAL, net TEXT, depth TEXT, source TEXT, PRIMARY KEY(mint,seconds));
CREATE INDEX IF NOT EXISTS survival_due ON horizons(anchor,status);
"""


def classify(bar, units, rules, pending=False):
    if not bar or not units or bar.liquidity_usd is None:
        return "unknown exitability",None
    terms = fill_terms(bar,None,D(units),rules)
    if isinstance(terms,str):
        return ("stranded position" if pending else "observed insufficient liquidity"),None
    px,qty,fee = terms
    net = px*qty-fee
    if net<=0:
        return "observed insufficient liquidity",None
    return ("exit with substantial loss" if net<D("6.40") else "valid executable exit"),str(net)


def note(db, mint, now, bar, rules, error=None, outage=False):
    """Anchor once at the first verified control decision, including rejections."""
    source = bar.features["source"] if bar and "source" in bar.features else None
    with db:
        db.execute("INSERT OR IGNORE INTO availability VALUES(?,?,?,?)",(mint,now,error,source))
        if bar:
            t = bar.timestamp.timestamp()
            journal = dict(db.execute("""SELECT name,kind FROM journal WHERE mint=? AND stamp=?
                AND kind IN ('signal','veto','reject')""",(mint,t)))
            if "baseline" in journal and not db.execute("SELECT 1 FROM cohort WHERE mint=?",(mint,)).fetchone():
                fields = facts(bar)
                fields["quote_age"] = t-parse_time(fields["last_trade"]).timestamp()
                previous = db.execute("""SELECT depth FROM ticks WHERE mint=? AND stamp<? ORDER BY stamp DESC
                                       LIMIT 1""",(mint,t)).fetchone()
                if previous and previous[0] and bar.liquidity_usd is not None:
                    fields["depth_change"] = str(bar.liquidity_usd-D(previous[0]))
                # This is a fixed-size capacity test, never an assumed purchase.
                units = str(D(8)/bar.close)
                veto = int(journal["memory"]=="veto") if "memory" in journal else None
                db.execute("INSERT INTO cohort VALUES(?,?,?,?,?,?,?)",
                           (mint,t,str(bar.close),dump(fields),journal["baseline"],veto,units))
                db.executemany("INSERT INTO horizons(mint,anchor,seconds) VALUES(?,?,?)",
                               [(mint,t,h) for h in HORIZONS])
        for row in db.execute("""SELECT h.*, c.units FROM horizons h JOIN cohort c USING(mint)
                WHERE h.mint=? AND ?-anchor-seconds BETWEEN 0 AND 120""",(mint,now)).fetchall():
            if row["status"] not in (None,"missing or stale quote","provider outage","unknown exitability"):
                continue
            valid = bar and parse_time(bar.features["last_trade"]).timestamp()>=row["anchor"]+row["seconds"]
            if valid:
                position = portfolios(db)["baseline"]
                pending = position["pending"].get(mint,{}).get("side")=="sell"
                status,net = classify(bar,row["units"],rules,pending)
            elif row["status"] is None:
                status,net = ("provider outage" if outage else "missing or stale quote"),None
            else:
                continue
            depth = str(bar.liquidity_usd) if valid and bar.liquidity_usd is not None else None
            db.execute("UPDATE horizons SET status=?,stamp=?,net=?,depth=?,source=? WHERE mint=? AND seconds=?",
                       (status,now,net,depth,source,mint,row["seconds"]))


def due(db,now,selected):
    with db:
        db.execute("""UPDATE horizons SET status='unknown exitability'
                      WHERE status IS NULL AND anchor+seconds+120<?""",(now,))
    rows = db.execute("""SELECT mint FROM horizons WHERE status IS NULL
                       AND ?-anchor-seconds BETWEEN 0 AND 120 ORDER BY anchor+seconds""",(now,))
    return [r[0] for r in rows if r[0] not in selected][:2]
