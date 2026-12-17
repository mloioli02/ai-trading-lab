"""Publish compact, reproducible study summaries. Never read a Phase 5 holdout."""
import csv
import json
import statistics
from collections import Counter
from pathlib import Path
from .archive import ROOT,sha


def read(path):
    return json.loads(path.read_text())


def export(directory):
    directory.mkdir(exist_ok=True,parents=True)
    lines = ["# Binance hourly historical evaluation", "",
             "Only historical estimates. All trial returns are net of modeled costs. No real trades.", ""]
    from .market import ASSETS,load,year_index,side,passive
    table = load()
    buy,sell = side(1)
    lines += ["## Reference audit", "",
              "Baseline USD-stablecoin reference. The fully invested comparison is hypothetical and ignores capacity. "
              "The registered simulation can miss a purchase and remain in cash. Specifically the opening SOL order "
              "failed in 2023, also affecting the equal-weight path. Exposure matching scales those simulated full-size "
              "paths after the fact. A smaller order might have filled. Do not infer superiority from that mismatch.",
              "", "|Market|Year|Full hold after modeled fees and impact|Capacity-limited hold|Blocked trend orders|",
              "|---|---|---:|---:|---:|"]
    for market,rows in zip(ASSETS,table):
        for year in (2023,2024,2025):
            a,b = year_index(year),year_index(year+1)
            net = rows[b-1,0]*sell/(rows[a+1,0]*buy)-1
            path,_,_ = passive(rows,a,b)
            _,failed,_ = passive(rows,a,b,True)
            lines.append(f"|{market}|{year}|{net:.2%}|{path[-1]-1:.2%}|{failed}|")
    summary,counts = [],Counter()
    all_trials = []
    rule_regimes = {}
    for name in ("rules","models"):
        folder = ROOT/(name+"-v1")
        data, manifest, diagnostic = [read(folder/(p+".json")) for p in ("results","manifest","diagnostics")]
        if data["manifest"] != sha((folder/"manifest.json").read_bytes()):
            raise ValueError("manifest hash mismatch")
        trials = data["trials"]
        if manifest["trials"] != [t["spec"] for t in trials]:
            raise ValueError("trial mismatch")
        all_trials.extend(trials)
        counts.update(t["decision"] for t in trials)
        (directory/(name+"-manifest.json")).write_text(json.dumps(manifest,sort_keys=True,indent=2))
        lines += [f"## {name.title()} · {len(trials)} trials",
                  f"Seal `{data['manifest']}` · commit `{manifest['commit']}` · "
                  f"CSCV below-median frequency {data['pbo']:.1%}.", "",
                  "Median compound returns by family and symbol, in percent. Trend and hold attempt full exposure subject to capacity. "
                  "Matched references scale to average exposure. Equal means equal-weight BTC, ETH and SOL.", "",
                  "|Family|Symbol|N|Base|2×|Delay|4×|Cash|Hold|Trend|Matched hold|Matched trend|",
                  "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for fam,symbol in sorted(set((t["spec"]["family"],t["spec"]["symbol"]) for t in trials)):
            part = [t for t in trials if t["spec"]["family"]==fam and t["spec"]["symbol"]==symbol]
            med = [statistics.median(t[k][c] for t in part) for k,fields in
                   [("tests",["base","double","delay","quad"]),("refs",["cash","hold","trend","matched_hold","matched_trend"])]
                   for c in fields]
            lines.append(f"|{fam}|{symbol}|{len(part)}|"+"|".join(f"{100*v:.2f}" for v in med)+"|")
        lines += ["","Nonexclusive failure counts",""]
        for key,n in Counter(r for t in trials for r in t["reasons"]).most_common():
            lines.append(f"- {key} · {n}")
        lines += ["", "Outer-year median net returns across configurations",""]
        for year in ("2023","2024","2025"):
            lines.append(f"- {year} · {statistics.median(t['year'][year]['net'] for t in trials):.2%}")
        lines += ["", "Conditional P&L per closed trade in USDT, pooled descriptively across trials. "
                  "The observations overlap. These averages cannot be traded as a portfolio.", ""]
        for state in ("bull","bear","low","mid","high","broad-up","broad-down"):
            vals = [v for t in trials for k,v in t["regimes"].items() if state in k.split(" ")[-1].split("/")]
            n = sum(v[0] for v in vals)
            if n:
                if name == "rules" and state in ("bull", "bear", "low", "high"):
                    rule_regimes[state] = sum(v[1] for v in vals)/n
                lines.append(f"- {state} · {sum(v[1] for v in vals)/n:.4f} over {n} trial exits")
        lines.append("")
        if name=="models":
            lines += ["## Calibration", "", "Equal-weight averages over outer fits. EV is in basis points per opportunity. "
                      "Realized targets include skipped opportunities and are not executed P&L.", "",
                      "|Model|Horizon|Brier|Log loss|ECE|AUC|Forecast EV|Realized EV|Approx SE|",
                      "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
            for fam in ("L","H"):
                for h in (6,24):
                    rows = [v for t in trials if t["spec"]["family"]==fam and t["spec"]["hold"]==h
                            for v in diagnostic[t["spec"]["id"]].values()]
                    values = [statistics.mean(v[k] for v in rows) for k in
                              ("brier","log_loss","ece","auc","predicted_ev","realized_ev","mean_se")]
                    lines.append(f"|{fam}|{h}h|"+"|".join(f"{v:.4f}" if i<4 else f"{v*10000:.2f}"
                                                          for i,v in enumerate(values))+"|")
                    summary.append(dict(model=fam,horizon=h,brier=values[0],ece=values[2]))
            lines += ["","### Reliability diagram","", "Horizontal axis is predicted probability. "
                      "Points show pooled observed rates, with repeated dependent observations. "
                      "Private diagnostics contain individual fold bands.","",
                      "|Probability bin|Mean forecast|Observed|Observed rate|","|---|---:|---:|---|"]
            bins = [b for v in diagnostic.values() for y in v.values() for b in y["reliability"]]
            for i in range(10):
                b = [row for row in bins if int(row[1]*10)==i]
                n = sum(x[0] for x in b)
                if n:
                    p,y = [sum(x[j]*x[0] for x in b)/n for j in (1,2)]
                    lines.append(f"|{i*10}–{(i+1)*10}%|{p:.2%}|{y:.2%}|{'▰'*round(30*y)}|")
    lines += ["","## Decision", "", "NO STRATEGY QUALIFIED." if not counts["shadow eligible"] else
              "See registry. Shadow eligibility is not activation.", "",
              "A, B, C and D denote scaled momentum, breakout, conditional reversal and rotation. "
              "L and H denote logistic regression and histogram boosting. Registry returns are fractions. "
              "Mean confidence limits are daily. Profit factor and ratios with zero denominators are undefined. "
              "The data gaps, overlapping training periods, stablecoin quote currency, approximate capacity and lack of historical books limit interpretation."]
    (directory/"historical.md").write_text("\n".join(lines)+"\n")
    fields = "n net on_deployed exposure expectancy sharpe sortino drawdown calmar profit_factor turnover win_rate avg_win avg_loss p holm dsr".split()
    with (directory/"registry.csv").open("w",newline="") as f:
        w = csv.writer(f,lineterminator="\n")
        w.writerow(["id","decision",*fields,"ci_low","ci_high","family","asset","hours","reasons"])
        for t in all_trials:
            values = [t[k] for k in fields]+t["daily_mean_ci"]
            w.writerow([t["spec"]["id"],t["decision"],*["" if v is None else f"{v:.6g}" for v in values],
                        t["spec"]["family"], t["spec"]["symbol"], t["spec"]["hold"], " | ".join(t["reasons"])])
    return dict(decisions=dict(counts),calibration=summary,rule_regimes=rule_regimes,
        issues=dict(Counter(r for t in all_trials for r in t["reasons"])),
        qualified=[t["spec"]["id"] for t in all_trials if t["decision"]=="shadow eligible"])


if __name__=="__main__":
    print(json.dumps(export(Path("reports")),indent=2))
