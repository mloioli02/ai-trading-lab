"""Causal features and diagnostic benchmarks on Binance spot only."""
import hashlib
import json
from datetime import UTC, datetime
import numpy as np
from .archive import ASSETS, START, END, ROOT

N = (END-START)//3600
LOOKBACK = 720
EMBARGO = LOOKBACK + 27
COST = .001
SPREAD = .0002  # half spread per side
SLIP = .0005
MINIMUM = 5.0   # historical proxy, USDT
SCENARIOS = {"base": (1, 2), "double": (2, 2), "delay": (1, 3), "quad": (4, 2)}


def year_index(year):
    return (int(datetime(year,1,1,tzinfo=UTC).timestamp())-START)//3600


def load(root=ROOT):
    quality = json.loads((root/"quality.json").read_text())
    table = np.full((3, N, 9), np.nan)
    for a, symbol in enumerate(ASSETS):
        file = root/(symbol+".csv")
        if hashlib.sha256(file.read_bytes()).hexdigest() != quality[symbol]["sha256"]:
            raise ValueError("normalized data changed")
        with file.open() as stream:
            next(stream)
            previous = -1
            for line in stream:
                venue, asset, stamp, *values = line.split(",")
                i, rest = divmod(int(stamp)-START,3600)
                if (venue != "binance" or symbol != asset or i <= previous or i >= N
                        or i < 0 or rest or len(values)!=9):
                    raise ValueError("venue, symbol, order or timestamp mismatch")
                previous = i
                if float(values[5]) > 0 and int(values[6]) > 0:
                    table[a,i] = values
    return table


def roll(x, width, function, previous=False):
    offset = int(previous)
    result = np.full(len(x), np.nan)
    windows = np.lib.stride_tricks.sliding_window_view(x,width)
    result[width-1+offset:] = function(windows[:len(windows)-offset], axis=1)
    return result


def robust(x):
    center = roll(x,168,np.median,True)
    def mad(w, axis):
        return np.median(abs(w-np.median(w,axis=axis)[:,None]),axis=axis)
    scale = roll(x,168,mad,True)*1.4826
    return (x-center)/np.where(scale>0,scale,np.nan)


def features(rows):
    o,h,l,c,v,q,count,tb,tq = rows.T
    p = np.log(c)
    result = {}
    for horizon in (1,6,24,168):
        r = np.full(len(p),np.nan)
        r[horizon:] = p[horizon:]-p[:-horizon]
        result["r"+str(horizon)] = r
    for horizon in (6,24,168):
        vol = np.sqrt(roll(result["r1"]**2,horizon,np.sum))
        result["vol"+str(horizon)] = vol
        result["z"+str(horizon)] = result["r"+str(horizon)]/(vol+1e-12)
    result["score"] = np.mean([np.clip(result[f"z{k}"],-3,3) for k in (6,24,168)],axis=0)
    for k in (24,72,168):
        result[f"high{k}"] = roll(h,k,np.max,True)
    alpha = 2/721
    weights = (1-alpha)**np.arange(719,-1,-1)
    avg = np.full(len(c),np.nan)
    avg[719:] = np.convolve(c,weights[::-1]/weights.sum(),mode="valid")
    result.update(close=c, ema=c/avg-1, surprise=robust(q), trade=robust(count),
                  imbalance=2*tq/q-1, reversal=robust(result["r1"]), width=h/l-1,
                  valid=np.isfinite(roll(c,720,np.sum)))
    return result


def eligible(rows, t, amount, factor=1):
    if t < 1 or t >= len(rows) or not np.isfinite(rows[t,0]) or amount < MINIMUM:
        return False
    # Lagged turnover is a stress proxy. No historical book is available.
    return bool(amount <= rows[t-1,5]*.00005/factor)


def side(factor):
    return (1+COST)*(1+(SPREAD+SLIP)*factor), (1-COST)*(1-(SPREAD+SLIP)*factor)


def passive(rows, start, end, trend=False, factor=1, delay=2):
    """Full-capital reference portfolio. A late daily close never buys at its own close."""
    buy, sell = side(factor)
    cash, qty, failures = 100., 0., 0
    last = np.nan
    daily = []
    for i in range(start,end):
        if trend and i % 24 == delay-1:
            past = rows[i-delay-29*24:i-delay+1:24,3]
            want = len(past)==30 and np.all(np.isfinite(past)) and past[-1] > past.mean()
        elif not trend and i == start + delay-1:
            want = True
        elif i == end-1:
            want = False
        else:
            want = None
        if want is not None and want != bool(qty):
            price = rows[i,0]
            if eligible(rows,i,cash if want else qty*price,factor):
                if want:
                    qty, cash = cash/(price*buy),0.
                else:
                    qty, cash = 0.,qty*price*sell
            else:
                failures += 1
        if np.isfinite(rows[i,3]):
            last = rows[i,3]
        if (i+1)%24 == 0:
            daily.append((cash+qty*last if qty else cash)/100)
    return np.array(daily), failures, bool(qty)


def matched(path, fraction):
    return 1 + fraction * (path - 1)
