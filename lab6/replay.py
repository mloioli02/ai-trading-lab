"""Read-only research replay. No broker and no production database."""
import numpy as np
from .market import ASSETS, eligible, features, passive, matched, side, SCENARIOS
from trading_lab.wall import check, exit_required, ALLOCATION


def environment(table, train):
    f = [features(x) for x in table]
    market = np.mean([x["r168"] for x in f], axis=0)
    ranks = np.stack([x["z168"] for x in f])
    winner = np.where(np.all(np.isfinite(ranks),axis=0),ranks.argmax(axis=0),-1)
    for x in f:
        x["relative"] = x["r168"] - market
        x["btc"] = f[0]["ema"]
        x["wide"] = market
        x["winner"] = winner
        x["allup"] = np.all(ranks>0,axis=0)
        x["terciles"] = np.nanquantile(x["vol24"][:train],[1/3,2/3])
    return f


def decisions(spec, fs, train):
    family = spec["family"]
    output = []
    for a,x in enumerate(fs):
        if spec["symbol"] not in ("equal",ASSETS[a]):
            continue
        if family=="A":
            mask = x["score"] > spec["threshold"]
        elif family=="B":
            mask = ((x["close"] > x[f"high{spec['lookback']}"]) &
                    (x["surprise"] > spec["threshold"]) & (x["imbalance"]>0))
        elif family=="C":
            limit = np.nanquantile(x["vol24"][:train],spec["cutoff"])
            mask = ((x["reversal"]<=spec["threshold"]) & (x["r24"]>=0) & (x["vol24"]<limit))
        elif family=="D":
            mask = (((np.arange(len(x["close"]))+1)%24==0) & (x["winner"]==a) &
                    (x["r168"]>0) & (x["r24"]>=0))
            if spec["unanimous"]:
                mask &= x["allup"]
        else:
            raise ValueError("unsupported family")
        for t in np.flatnonzero(mask & x["valid"] & np.isfinite(x["btc"]) & np.isfinite(x["wide"])):
            scale = min(1.,.03/(x["vol24"][t]+1e-12)) if family=="A" else 1.
            output.append((int(t),a,float(scale)))
    return sorted(output)


def state(x,t):
    level = ("low","mid","high")[int(np.searchsorted(x["terciles"],x["vol24"][t]))]
    return "/".join(("bull" if x["btc"][t]>0 else "bear",level,
                     "broad-up" if x["wide"][t]>0 else "broad-down"))


def simulate(table, fs, signals, start, end, hold, scenario):
    factor, lag = SCENARIOS[scenario]
    buy, sell = side(factor)
    cash = 100.
    path = np.full(end-start,100.)
    busy = start
    opening = 100.
    trades = []
    deployed = turnover = 0.
    missed = retries = 0
    stranded = False
    halt_day = -1
    for t,a,scale in signals:
        enter = t+lag
        if t < start or enter<busy or enter+hold>=end or enter//24==halt_day:
            continue
        rows = table[a]
        size = cash * ALLOCATION * min(1.,scale)
        day_start = enter//24*24-start
        opening = path[day_start-1] if day_start>0 else 100.
        if not eligible(rows,enter,size,factor) or check(
                "buy",size,cash,0.,opening,rows[enter-1,5]*.0001/factor,0,.0004*factor):
            missed += 1
            continue
        qty = size/(rows[enter,0]*buy)
        cash -= size
        turnover += size
        mark = qty*rows[enter,0]
        due = enter+hold
        for i in range(enter,end):
            if i%24==0 and i>enter:
                opening = cash+mark
            if i>=due:
                gross = qty*rows[i,0]
                if eligible(rows,i,gross,factor) and not check(
                        "sell",gross,cash,gross,opening,rows[i-1,5]*.0001/factor,0,.0004*factor):
                    pnl = gross*sell-size
                    cash += gross*sell
                    turnover += gross
                    trades.append((int(t),ASSETS[a],state(fs[a],t),float(pnl),float(size),i-enter))
                    busy = i
                    path[i-start] = cash
                    break
                retries += 1
            if np.isfinite(rows[i,3]):
                mark = qty*rows[i,3]
                if exit_required(cash+mark,mark,opening):
                    halt_day = i//24
                    due = min(due,i+1)
            deployed += mark/max(cash+mark,1e-12)
            path[i-start] = cash+mark
        else:
            stranded = True
            break
        # Do not use the proceeds before the observed exit.
        if busy<end:
            path[busy-start:] = cash
    daily = path[23::24]/100.
    return daily, trades, dict(missed=missed,retries=retries,stranded=stranded,
                                exposure=deployed/(end-start),turnover=turnover/100.)


def references(table,start,end):
    refs = {}
    for scenario,(factor,lag) in SCENARIOS.items():
        for trend in (False,True):
            paths = []
            for a,rows in enumerate(table):
                path, failed, stuck = passive(rows,start,end,trend,factor,lag)
                refs[scenario,ASSETS[a],trend] = path
                paths.append(path)
            refs[scenario,"equal",trend] = np.mean(paths,axis=0)
    return refs


def evaluate(spec,table,fs,signals,start,end,refs):
    output = {}
    for scenario in SCENARIOS:
        path,trades,info = simulate(table,fs,signals,start,end,spec["hold"],scenario)
        hold, trend = [refs[scenario,spec["symbol"],v] for v in (False,True)]
        h,t = [matched(x,info["exposure"]) for x in (hold,trend)]
        returns = [np.diff(np.r_[1.,x])/np.r_[1.,x[:-1]] for x in (path,h,t)]
        output[scenario] = dict(net=float(path[-1]-1),n=len(trades),hold=float(hold[-1]-1),
            trend=float(trend[-1]-1),matched_hold=float(h[-1]-1),matched_trend=float(t[-1]-1),
            cash=0.,**info)
        if scenario=="base":
            output[scenario].update(daily=np.stack(returns).tolist(),trades=trades)
    return output
