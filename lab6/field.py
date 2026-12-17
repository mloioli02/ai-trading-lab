"""Prospective diagnostics only. Never train on unobserved exits or pooled venues."""
import argparse
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from collections import Counter
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from .archive import immutable, sha

LABELS = {"valid executable exit":1,"exit with substantial loss":1,
          "stranded position":0,"observed insufficient liquidity":0}


def connect(path):
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory = sqlite3.Row
    db.execute("BEGIN")
    return closing(db)


def compare(samples, split, embargo):
    """Frozen 70/30 split with training-only medians and fixed L2 strength."""
    if len(samples)<300:
        return {"status":"insufficient evidence","n":len(samples)}
    x = np.array(samples,float)
    t = x[int(len(x)*.7),0]
    train,test = x[x[:,0]<t-embargo],x[x[:,0]>=t]
    if any(len(part)<60 or min(Counter(part[:,1]).values())<20 or len(set(part[:,1]))<2
           for part in (train,test)):
        return {"status":"insufficient classes","n":len(samples)}
    errors = []
    for end in (split+2,x.shape[1]):
        from sklearn.impute import SimpleImputer
        model = make_pipeline(SimpleImputer(strategy="median",add_indicator=True),
                              StandardScaler(),LogisticRegression(alpha=1.,max_iter=500))
        model.fit(train[:,2:end],train[:,1])
        p = model.predict_proba(test[:,2:end])[:,1]
        errors.append(float(np.mean((p-test[:,1])**2)))
    return dict(status="descriptive only",n=len(samples),base_brier=errors[0],
                augmented_brier=errors[1],improvement=errors[0]-errors[1])


def survival(db):
    result = {}
    for horizon in (300,900,1800):
        counts = Counter()
        samples = []
        for row in db.execute("""SELECT c.*,h.status FROM cohort c JOIN horizons h USING(mint)
                               WHERE h.seconds=? ORDER BY c.stamp""",(horizon,)):
            counts[row["status"] or "pending"] += 1
            if row["status"] not in LABELS or row["memory_veto"] is None:
                continue
            fields = json.loads(row["facts"])
            features = [fields.get(k) for k in ("liquidity_usd","age_seconds","market_cap_usd",
                "top10_share","dev_sold_share_of_bought","early_buy_share","depth_change",
                "quote_age","buys_5m","sells_5m")]
            samples.append([row["stamp"],LABELS[row["status"]],row["memory_veto"],*features])
        result[horizon] = dict(observed=dict(counts),vs_memory=compare(samples,1,horizon+120))
    return result


def book_study(db, venue, market):
    rows = db.execute("""SELECT v.*, (SELECT base_24h FROM volumes x WHERE x.venue=v.venue
        AND x.market=v.market AND x.received<=v.received AND x.received>v.received-1800
        ORDER BY x.received DESC LIMIT 1) AS volume
        FROM venues v WHERE venue=? AND market=? AND problem IS NULL ORDER BY received""",
        (venue,market)).fetchall()
    labels = {k:[] for k in ("adverse_move","depth_decay","delayed_ask_improves")}
    for a,b,c in zip(rows,rows[1:],rows[2:]):
        if not (30<=b["received"]-a["received"]<=120 and 30<=c["received"]-b["received"]<=120):
            continue
        if b["volume"] is None:
            continue
        x = [b["bid"]/a["bid"]-1,b["volume"],b["spread"],b["imbalance"]]
        y = [c["bid"]<b["bid"], c["bid_size"]<b["bid_size"]/2, c["ask"]<b["ask"]]
        for name,value in zip(labels,y):
            labels[name].append([b["received"],int(value),*x])
    return {k:compare(v,3,240) for k,v in labels.items()}


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("benchmark",type=Path)
    p.add_argument("liquid",type=Path)
    p.add_argument("out",type=Path)
    args = p.parse_args()
    plan = dict(registered=datetime.now(UTC).isoformat(),trials=3+3*2*3,
                models="L2 fixed, 70/30 chronological. Brier diagnostic only. No qualification.",
                code=sha(Path(__file__).read_bytes()))
    immutable(args.out/"plan.json",json.dumps(plan).encode())
    with connect(args.benchmark) as live,connect(args.liquid) as market:
        result = dict(considered=live.execute("SELECT count(*) FROM considered").fetchone()[0],
                      survival=survival(live),
                      books={v+" "+m:book_study(market,v,m) for v in ("coinbase","kraken")
                             for m in ("BTC-USD","ETH-USD","SOL-USD")})
    immutable(args.out/"results.json",json.dumps(result,indent=2).encode())
