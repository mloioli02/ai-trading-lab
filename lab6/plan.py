"""Finite research generations. No activation code or access to portfolio files."""
from itertools import product
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from .archive import ASSETS, ROOT, immutable, sha
from .market import EMBARGO, SCENARIOS, year_index

YEARS = (2023, 2024, 2025)
TRIALS = 158  # 92 deterministic + 66 ML. Include every challenger, even if discarded.
NOTES = {
    "A": ("Trend persistence after volatility scaling", ["R01","R02","R04","R06"],
          "Mean log return / root sum squared hourly returns for 6,24,168 h, clipped per leg to +/-3, epsilon 1e-12. Enter strictly above threshold. Size multiplier min(1, .03/24h realized vol)."),
    "B": ("Aggressive buying may confirm a costly breakout", ["R09","R10","R14"],
          "Close above prior maximum high, quote volume surprise strictly above threshold, 2*taker quote/quote-1 positive."),
    "C": ("Transient losses may reverse outside falling and extreme markets", ["R05","R07","R08"],
          "Hourly log return surprise at or below threshold, nonnegative 24h return, realized 24h sigma below expanding training quantile."),
    "D": ("Relative and absolute trend agreement", ["R03","R04"],
          "At 00 UTC rank last completed 168h volatility-scaled returns. Buy top with positive 168h and nonnegative 24h trend. Variant also requires unanimous positive weekly direction."),
    "L": ("Cost-clearing class may separate opportunity from noise", ["R12","R13"],
          "Standardized L2 logistic, disjoint Platt calibration and positive conservative conditional EV."),
    "H": ("Small nonlinear interactions may improve net EV", ["R12","R13"],
          "Histogram gradient boosting, same target and calibration. Must beat logistic by 50 bp aggregate portfolio return.")
}


def grid(ml=False):
    rows = []
    for symbol in ASSETS:
        if ml:
            for hold in (6,24):
                for c in (.1,1.,10.):
                    rows.append(dict(family="L",symbol=symbol,hold=hold,C=c))
                for depth, rate, it in product((2,3),(.03,.1),(100,300)):
                    rows.append(dict(family="H",symbol=symbol,hold=hold,depth=depth,rate=rate,it=it))
        else:
            for threshold, hold in product((.25,.50,.75),(6,24)):
                rows.append(dict(family="A",symbol=symbol,threshold=threshold,hold=hold))
            for lookback, threshold, hold in product((24,72,168),(1.5,2.),(6,24)):
                rows.append(dict(family="B",symbol=symbol,lookback=lookback,threshold=threshold,hold=hold))
            for threshold, cutoff, hold in product((-2.,-2.5,-3.),(.90,.95),(4,12)):
                rows.append(dict(family="C",symbol=symbol,threshold=threshold,cutoff=cutoff,hold=hold))
    if not ml:
        rows += [dict(family="D",symbol="equal",unanimous=b,hold=24) for b in (False,True)]
    for i, row in enumerate(rows):
        row["id"] = ("ML" if ml else "DT")+f"{i+1:03}"
    return rows


def folds():
    for year in YEARS:
        start, end = year_index(year), year_index(year+1)
        train = start-EMBARGO
        yield year, train, start, end


def register(ml=False):
    folder = ROOT/("models-v1" if ml else "rules-v1")
    target = folder/"manifest.json"
    if subprocess.check_output(["git","status","--porcelain","--","lab6","requirements-research.txt"]):
        raise RuntimeError("Commit research code before registration")
    commit = subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    market = json.loads((ROOT/"quality.json").read_text())
    manifest = dict(version=1, venue="Binance spot USDT", assets=ASSETS, folds=list(folds()),
        registered=datetime.now(UTC).isoformat(), commit=commit, trials=grid(ml),
        hypotheses={k:v for k,v in NOTES.items() if (k in "LH")==ml},
        code={p.name:sha(p.read_bytes()) for p in sorted(Path("lab6").glob("*.py"))},
        inputs={s:market[s]["sha256"] for s in ASSETS},
        execution="100 USDT initially. Long 8%, nonoverlap. Signal at t close, buy open t+2, exit open t+2+hold. Fees 10bp, half spread 2bp and slippage 5bp each way. Delay stress t+3. Orders >=5, <=0.005% lagged turnover divided by stress factor. Retry blocked exits. Never credit absent fills.",
        scenarios=SCENARIOS, benchmarks=["cash","hold","30-day daily trend","equal-weight for D","mean exposure matched"],
        features="Trailing completed bars only. Robust surprises subtract prior 168h median, divide by 1.4826 MAD. Undefined if zero. BTC finite normalized trailing 720h EMA. Empirical 24h vol terciles fit before embargo.",
        model="1/6/24/168h log returns, 24h vol, range, EMA distance, volume/trade surprises, TI, weekly relative trend, BTC EMA. Net delayed open return > 10bp. Two inner expanding folds. Platt calibration. Conditional EV above two block-adjusted SE with >=30 nonoverlapping-equivalent cases per class. No book backfill.",
        inference="Daily excess vs cash and exposure-matched passive and trend. Worst one-sided 14-day circular block bootstrap p (9999 draws). Holm familywise .05 across 158 slots. DSR and 8-slice CSCV PBO diagnostics.",
        gate="Asset-specific. At least 50 closes, positive expectancy and total, two positive years, no year >75% of positive P&L, all stresses positive, no stranded exit, beat matched references after costs, adjusted p<=.05. ML must win inner selection in all folds and nonlinear adds >=50bp. No waiver. No automatic launch.")
    data = json.dumps(manifest,sort_keys=True,indent=2).encode()
    if target.exists():
        raise FileExistsError("generation already sealed, use existing results")
    immutable(target,data)
    immutable(folder/"manifest.sha256", (sha(data)+"\n").encode())
    return folder, manifest, sha(data)
