"""Local-only purged probability models and one-cost conditional EV."""
from itertools import groupby
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
from .archive import ASSETS
from .market import EMBARGO, side

BUFFER = .001
FEATURES = ("r1","r6","r24","r168","vol24","width","ema","surprise","trade","imbalance","relative","btc")


def outcomes(rows,h):
    """Feature close t. Buy open t+2. Sell open t+2+h. No invented prices at gaps."""
    buy,sell = side(1)
    y = np.full(len(rows),np.nan)
    y[:-h-2] = rows[h+2:,0]*sell/(rows[2:-h,0]*buy)-1
    return y


def ev(p,up,down):
    return p*up+(1-p)*down


def calibration(p,r,h):
    y = r>BUFFER
    bins = []
    error = 0.
    for j in range(10):
        selected = np.minimum(9,(p*10).astype(int))==j
        if not selected.any():
            continue
        observed,estimate = y[selected].mean(),p[selected].mean()
        n = int(selected.sum())
        # Approximate Wilson bands with horizon-adjusted effective counts.
        m = max(1,n/h)
        center = (observed+1.92/m)/(1+3.84/m)
        radius = 1.96*np.sqrt(observed*(1-observed)/m+.96/m**2)/(1+3.84/m)
        bins.append([n,float(estimate),float(observed),float(max(0,center-radius)),float(min(1,center+radius))])
        error += n*abs(observed-estimate)
    return dict(brier=float(np.mean((y-p)**2)),ece=float(error/len(y)),reliability=bins,
        log_loss=float(-np.mean(np.where(y,np.log(p),np.log1p(-p)))),
        auc=float(roc_auc_score(y,p)) if len(set(y))==2 else None)


def partition(n,h):
    # Chronological fit, purge, calibration. Neither can see the next block.
    boundary = int(.78*n)
    return slice(0,boundary-EMBARGO),slice(boundary,n-h-2)


def fit(spec,X,r,n,start,end):
    h = spec["hold"]
    training,cal = partition(n,h)
    valid = np.isfinite(X).all(axis=1)
    def indices(s):
        subset = np.arange(len(X))[s]
        return subset[valid[subset] & np.isfinite(r[subset])]
    a,b = indices(training),indices(cal)
    test = np.flatnonzero(valid[start:end-h-2])+start
    if len(test)==0 or any(len(np.unique(r[ix]>BUFFER))<2 for ix in (a,b)):
        raise ValueError("insufficient classes or test history")
    transform = StandardScaler().fit(X[a])
    if spec["family"]=="L":
        model = LogisticRegression(alpha=1/spec["C"],max_iter=600)
    else:
        model = HistGradientBoostingClassifier(max_depth=spec["depth"],learning_rate=spec["rate"],
            max_iter=spec["it"],early_stopping=False,random_state=19)
    model.fit(transform.transform(X[a]),r[a]>BUFFER)
    def raw(ix):
        return model.decision_function(transform.transform(X[ix])).reshape(-1,1)
    platt = LogisticRegression(max_iter=500).fit(raw(b),r[b]>BUFFER)
    p = np.clip(platt.predict_proba(raw(test))[:,1],1e-7,1-1e-7)
    positive,other = r[a][r[a]>BUFFER],r[a][r[a]<=BUFFER]
    u,d = positive.mean(),other.mean()
    pred = ev(p,u,d)
    se = np.sqrt(h*(p**2*positive.var()/len(positive)+(1-p)**2*other.var()/len(other)
                     +(u-d)**2*p*(1-p)/len(b)))
    keep = (pred>2*se) & (min(len(positive),len(other))>=30*h)
    # Evaluation labels are joined only AFTER all decisions have been made.
    obs = np.isfinite(r[test])
    metrics = calibration(p[obs],r[test[obs]],h)
    metrics.update(train_last=int(a[-1]),cal_first=int(b[0]),cal_last=int(b[-1]),test_first=int(test[0]),
        samples=len(test),available_labels=int(obs.sum()),selected=int(keep.sum()),
        return_quantiles=[np.quantile(z,[.05,.5,.95]).tolist() for z in (positive,other)],
        conditional_means=[float(u),float(d)],predicted_ev=float(pred[obs].mean()),
        realized_ev=float(r[test[obs]].mean()),mean_se=float(se.mean()),
        downside=float(np.quantile(r[a],.05)), drift=float(np.max(abs(transform.transform(X[test]).mean(axis=0)))))
    memory = np.column_stack((test,p,pred,se,keep,r[test]))
    return test[keep],metrics,memory


def signals(table,fs,train,start,end,trials,folder,year):
    from .run import inner
    from .archive import immutable
    import io
    result = {}
    matrix = [np.column_stack([f[k] for k in FEATURES]) for f in fs]
    # Complete all logistic fits before beginning the challenger in each outer split.
    order = sorted(trials,key=lambda s:(s["family"]!="L",s["symbol"],s["hold"]))
    group = lambda s:(s["family"],s["symbol"],s["hold"])
    with threadpool_limits(limits=1):
        for (_,market,h),specs in groupby(order,group):
            a = ASSETS.index(market)
            X,r = matrix[a],outcomes(table[a],h)
            candidates = list(specs)
            losses = {}
            for spec in candidates:
                scores = [fit(spec,X,r,n,b,e)[1]["log_loss"] for n,b,e in inner(train)]
                losses[spec["id"]] = float(np.mean(scores))
            winner = min(losses,key=losses.get)
            for spec in candidates:
                key = spec["id"]
                hours,metrics,memory = fit(spec,X,r,train,start,end)
                stream = io.BytesIO()
                np.save(stream,memory,allow_pickle=False)
                immutable(folder/"predictions"/f"{year}-{key}.npy",stream.getvalue())
                metrics.update(winner=key==winner,inner_loss=losses[key])
                result[key] = ([(int(t),a,1.) for t in hours],metrics)
    return result
