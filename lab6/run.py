"""Single-pass, locally sealed experiments."""
import argparse
import json
import time
from copy import copy
from pathlib import Path

import numpy as np

from .archive import immutable, sha, ROOT
from .market import load, EMBARGO
from .plan import folds, register
from .replay import decisions, environment, evaluate, references, simulate
from .stats import adjudicate, summarize


def inner(train):
    for fraction in (.65,.82):
        cut = int(train*fraction)//24*24
        end = min(train//24*24,cut+int(train*.16)//24*24)
        yield cut-EMBARGO,cut,end


def reset(fs,train):
    for x in fs:
        x["terciles"] = np.nanquantile(x["vol24"][:train],[1/3,2/3])


def save(path,value):
    immutable(path,(json.dumps(value,sort_keys=True,allow_nan=False)+"\n").encode())


def execute(ml=False):
    start_time = time.monotonic()
    table = load()
    folder,manifest,seal = register(ml)
    print("Registered",seal,len(manifest["trials"]),flush=True)
    trials = manifest["trials"]
    forward = {p["id"]:{} for p in trials}
    extra = {p["id"]:{} for p in trials}
    fs = environment(table, next(folds())[1])
    for year,train,start,end in folds():
        refs = references(table,start,end)
        reset(fs,train)
        if ml:
            from .predict import signals
            proposals = signals(table,fs,train,start,end,trials,folder,year)
        for spec in trials:
            key = spec["id"]
            if ml:
                orders,notes = proposals[key]
                extra[key][year] = notes
            else:
                diagnostics = []
                for n,a,b in inner(train):
                    reset(fs,n)
                    path,trades,_ = simulate(table,fs,decisions(spec,fs,n),a,b,spec["hold"],"base")
                    diagnostics.append(dict(train=n,start=a,end=b,n=len(trades),net=float(path[-1]-1)))
                reset(fs,train)
                extra[key][year] = diagnostics
                orders = decisions(spec,fs,train)
            forward[key][year] = evaluate(spec,table,fs,orders,start,end,refs)
        print("Completed",year,round(time.monotonic()-start_time,1),"seconds",flush=True)
        save(folder/f"fold-{year}.json",{k:v[year] for k,v in forward.items()})
    items = [summarize(p,forward[p["id"]]) for p in trials]
    if ml:
        for spec,(s,x) in zip(trials,items):
            if not all(v["winner"] for v in extra[spec["id"]].values()):
                s["reasons"].append("unstable inner selection")
            if spec["family"]=="H":
                baseline = max(m["net"] for q,(m,_) in zip(trials,items)
                               if q["family"]=="L" and q["symbol"]==spec["symbol"] and q["hold"]==spec["hold"])
                if s["net"]<baseline+.005:
                    s["reasons"].append("no incremental value")
    diagnostic = adjudicate(items)
    result = dict(manifest=seal,elapsed=time.monotonic()-start_time,pbo=diagnostic,
                  trials=[dict(spec=p,**s) for p,(s,x) in zip(trials,items)])
    save(folder/"diagnostics.json",extra)
    save(folder/"results.json",result)
    print("Qualifiers", [s["spec"]["id"] for s in result["trials"] if s["decision"]=="shadow eligible"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("family",choices=["rules","models"])
    execute(parser.parse_args().family=="models")
