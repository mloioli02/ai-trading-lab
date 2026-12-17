"""Daily inference and explicit qualification gates. No intraday pseudo-replication."""
from itertools import combinations
from math import sqrt
from statistics import NormalDist
import numpy as np

from .plan import TRIALS

NORMAL = NormalDist()


def compare(values):
    """Joint resampling of aligned days. Worst benchmark p is an intersection test."""
    n = len(values)
    if n < 140:
        return 1.,[None,None]
    rng = np.random.default_rng(417)
    v = np.concatenate((values,values[:14]),axis=0)
    sums = np.vstack((np.zeros(v.shape[1]),v.cumsum(axis=0)))
    blocks = sums[14:14+n]-sums[:n]
    k,r = divmod(n,14)
    results = []
    for _ in range(10):
        indices = rng.integers(n,size=(1000,k))
        offsets = rng.integers(n,size=1000)
        results.append((blocks[indices].sum(axis=1)+sums[offsets+r]-sums[offsets])/n)
    sample = np.concatenate(results)[:9999]
    p = (1+(sample>=2*values.mean(axis=0)).sum(axis=0))/10000
    return float(max(p)), np.quantile(sample[:,0],[.025,.975]).tolist()


def holm(ps,total=TRIALS):
    result = [1.]*len(ps)
    bound = 0
    for i,j in enumerate(np.argsort(ps)):
        bound = max(bound, (len(ps)-i)*total/len(ps)*ps[j])
        result[j] = min(1.,float(bound))
    return result


def dsr(x,dispersion):
    """Diagnostic DSR with all trials charged, daily skew and non-excess kurtosis."""
    if not x.std() or len(x)<140 or not dispersion:
        return None
    z = (x-x.mean())/x.std()
    s = x.mean()/x.std()
    expected = dispersion*(.422784*NORMAL.inv_cdf(1-1/TRIALS)+.577216*NORMAL.inv_cdf(1-1/(TRIALS*2.71828)))
    variance = 1 - (z**3).mean()*s + ((z**4).mean()-1)*s*s/4
    return NORMAL.cdf((s-expected)*sqrt((len(x)-1)/variance)) if variance>0 else None


def pbo(matrix):
    if len(matrix)<8 or matrix.shape[1]<320:
        return None
    blocks = np.array_split(matrix,8,axis=1)
    scores = []
    for indices in combinations(range(8),4):
        a,b = [np.concatenate([x for i,x in enumerate(blocks) if (i in indices)==flag],axis=1)
               for flag in (True,False)]
        def rank(x):
            return x.mean(1)/np.maximum(x.std(1),1e-12)
        winner = rank(a).argmax()
        scores.append(rank(b)[winner]<=np.median(rank(b)))
    return float(np.mean(scores))


def summarize(spec, years):
    base = [v["base"] for v in years.values()]
    x,h,t = np.concatenate([np.array(y["daily"]) for y in base],axis=1)
    p,ci = compare(np.column_stack([x,x-h,x-t]))
    trades = [z for y in base for z in y["trades"]]
    pnl = np.array([r[3] for r in trades])
    invested = sum(r[4] for r in trades)
    gains,losses = pnl[pnl>0], pnl[pnl<0]
    curve = np.r_[1.,(1+x).cumprod()]
    dd = float(1-(curve/np.maximum.accumulate(curve)).min())
    annual = curve[-1]**(365/len(x))-1
    downside = np.sqrt(np.mean(np.minimum(x,0)**2))
    def net(key,scenario="base"):
        return float(np.prod([1+v[scenario][key] for v in years.values()])-1)
    tests = {sc:net("net",sc) for sc in next(iter(years.values()))}
    refs = {key:net(key) for key in ("hold","trend","cash","matched_hold","matched_trend")}
    positive = [y["net"] for y in base if y["net"]>0]
    reasons = []
    if len(positive)<2 or max(positive,default=0)>.75*sum(positive):
        reasons.append("period instability")
    if min(tests.values())<=0 or pnl.sum()<=0:
        reasons.append("nonpositive expectancy or cost stress")
    if tests["base"]<=max(refs["matched_hold"],refs["matched_trend"]):
        reasons.append("matched benchmark")
    if any(o["stranded"] for y in years.values() for o in y.values()):
        reasons.append("stranded")
    if len(pnl)<50:
        reasons.append("insufficient closes")
    by_state = {}
    for _,asset,regime,profit,amount,duration in trades:
        group = by_state.setdefault(asset+" "+regime,[0,0.])
        group[0] += 1
        group[1] += profit
    stats = dict(net=tests["base"],tests=tests,refs=refs,n=len(pnl),exposure=float(np.mean([v["exposure"] for v in base])),
        expectancy=float(pnl.mean()) if len(pnl) else None, on_deployed=float(pnl.sum()/invested) if invested else None,
        sharpe=float(x.mean()/x.std()*sqrt(365)) if x.std() else None,
        sortino=float(x.mean()/downside*sqrt(365)) if downside else None,
        calmar=float(annual/dd) if dd else None,drawdown=dd,profit_factor=float(-gains.sum()/losses.sum()) if len(losses) else None,
        turnover=sum(y["turnover"] for y in base),win_rate=len(gains)/len(pnl) if len(pnl) else None,
        avg_win=float(gains.mean()) if len(gains) else None,avg_loss=float(losses.mean()) if len(losses) else None,
        daily_mean_ci=ci,p=p,regimes=by_state,reasons=reasons)
    stats["year"] = {y:{k:v for k,v in row["base"].items() if k not in ("trades","daily")} for y,row in years.items()}
    return stats,x


def adjudicate(items):
    ps = holm([s["p"] for s,x in items])
    sigma = float(np.std([x.mean()/x.std() for _,x in items if x.std()])) if any(x.std() for _,x in items) else 0.
    for (s,x),p in zip(items,ps):
        s.update(holm=p,dsr=dsr(x,sigma))
        if p>.05:
            s["reasons"].append("multiplicity")
        s["decision"] = ("inconclusive" if s["n"]<50 else "rejected" if s["reasons"] else "shadow eligible")
    return pbo(np.stack([x for s,x in items]))
