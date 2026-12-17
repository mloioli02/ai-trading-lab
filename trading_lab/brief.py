"""Night shift. Inputs are read-only snapshots. Output is plain text advice."""
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path

from .research import execution_study
from .shadow import review as milestone
from .verification import check_execution_study


def reader(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    db.row_factory = sqlite3.Row
    db.execute("BEGIN")
    return closing(db)


def benchmark_review(db, day, span, ideas):
    notes = []
    daily = db.execute("SELECT payload FROM daily WHERE day=?", (str(day),)).fetchone()
    if daily:
        data = json.loads(daily[0])
        notes.append(f"Benchmark coverage · {data['accepted']}/{data['attempts']} fresh · "
                     f"{data['errors']} incidents · {data['cycles']} cycles")
        for name, row in data["accounts"].items():
            notes.append(f"{name} · marked ${float(row['marked']):.2f} ({float(row['change']):+.2f}) "
                         f"· realized {float(row['realized_change']):+.2f} · "
                         f"exit estimate ${float(row['executable']):.2f} · stale ${float(row['stale_value']):.2f}")
    else:
        notes.append("No benchmark daily snapshot for this UTC day.")
    rows = list(db.execute("SELECT * FROM journal WHERE stamp>=? AND stamp<?", span))
    fills = [r for r in rows if r["kind"] in ("buy","sell")]
    fees = sum(Decimal(r["fee"] or 0) for r in fills)
    notes.append(f"Benchmark paper trades · {len(fills)} fills · fees ${fees:.4f}")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='horizons'").fetchone():
        stats = dict(db.execute("""SELECT COALESCE(status,'pending'),count(*) FROM horizons
            WHERE anchor>=? AND anchor<? GROUP BY status""",span))
        notes.append(f"Exit checks for decision cohort · {stats or 'no eligible decisions'}")
    failed = Counter(r["reason"] for r in rows if r["kind"] == "failed")
    rejected = [r for r in rows if r["kind"] in ("reject", "veto")]
    follow = [Decimal(r["after_30m"]) / Decimal(r["price"]) - 1 for r in rejected
              if r["after_30m"] and r["price"] and r["stamp"] + 1920 <= span[1]]
    lost = Counter(r["name"] for r in rows if r["kind"] == "sell" and Decimal(r["pnl"]) < 0)
    risk = Counter(r["reason"] for r in rows if r["kind"] == "sell"
                   and r["reason"] in ("drawdown", "stop loss", "trailing stop"))
    stops = db.execute("""SELECT count(*) FROM incidents WHERE stamp>=? AND stamp<?
                       AND detail='operator stop'""", span).fetchone()[0]
    notes.append(f"Failed fills {sum(failed.values())} · rejections {len(rejected)} · "
                 f"observed 30m follow-ups {len(follow)} ({sum(x > 0 for x in follow)} positive before costs)")
    notes.append(f"Risk exits {dict(risk)} · blocked polls {stops} · losing closes {dict(lost)}")
    prior = (span[0]-86400, span[0])
    previous = db.execute("""SELECT count(*), sum(kind='failed'), avg(CASE WHEN kind='sell'
        THEN CAST(pnl AS REAL) END) FROM journal WHERE stamp>=? AND stamp<?""", prior).fetchone()
    closes = [float(r["pnl"]) for r in fills if r["kind"]=="sell" and r["pnl"] is not None]
    if previous[0]:
        notes.append(f"Prior UTC day · {previous[1]} failed fills")
        if closes and previous[2] is not None:
            avg = sum(closes)/len(closes)
            notes.append(f"Mean close P&L across benchmarks · ${avg:.4f} vs prior ${previous[2]:.4f}")
            if avg < previous[2]:
                ideas.append(f"Review the drop in mean P&L over {len(closes)} closes. Separate it by strategy.")
    if failed:
        reason, count = failed.most_common(1)[0]
        ideas.append(f"Replay {count} failed attempts ({reason}) under doubled latency and reduced depth.")
    missing = sum(r["reason"] == "unavailable liquidity" for r in rejected)
    if missing:
        ideas.append(f"Audit exact-pool coverage for {missing} missing-depth rejections across both feeds.")
    if lost:
        name, count = lost.most_common(1)[0]
        ideas.append(f"Compare {name}'s {count} losing exits with matched entry cohorts after fees.")
    if follow:
        ideas.append(f"Compare the {len(follow)} observed rejection outcomes with costs and censoring.")
    return notes


def liquid_review(db, day, span, ideas):
    notes = []
    books = dict(db.execute("""SELECT market,count(*) FROM books WHERE received>=? AND received<?
                              GROUP BY market""", span))
    events = Counter(dict(db.execute("""SELECT kind,count(*) FROM log WHERE stamp>=? AND stamp<?
                                         GROUP BY kind""", span)))
    notes.append(f"Liquid books {books or 'none recorded'} · events {dict(events)}")
    for market in sorted(books):
        rows = list(db.execute("""SELECT * FROM books WHERE market=? AND received>=? AND received<?
                                  ORDER BY stamp""", (market, *span)))
        first,last = rows[0],rows[-1]
        if len(rows)>1:
            change = (last["bid"]+last["ask"])/(first["bid"]+first["ask"])-1
            hold = last["bid"]*.999*.994/(first["ask"]*1.001*1.006)-1
            notes.append(f"{market} · observed mid {change:+.2%} · hypothetical hold {hold:+.2%} "
                         "· cash 0% (first to last book, costs included, size unverified)")
        study = execution_study(rows)
        if not check_execution_study(rows, study):
            notes.append(f"{market} · book quality or independent count mismatch")
            continue
        blocked = study["constrained"]
        notes.append(f"{market} · {blocked}/{len(rows)} books constrained at $8 after depth shock")
        if blocked:
            ideas.append(f"Compare {market} spreads and sizes on a second venue. "
                         f"Constrained observations here totaled {blocked}. Keep the same limits.")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='venues'").fetchone():
        for row in db.execute("""SELECT venue,count(*),count(problem),avg(latency_ms),avg(CASE WHEN problem IS NULL THEN spread END)
                FROM venues WHERE received>=? AND received<? GROUP BY venue""",span):
            spread = "unknown" if row[4] is None else f"{1e4*row[4]:.2f} bp"
            notes.append(f"{row[0]} · {row[1]} requests · {row[2]} unavailable · "
                         f"{row[3]:.0f} ms mean · spread {spread}")
            if row[2]:
                ideas.append(f"Review {row[2]} unavailable {row[0]} books before relying on depth.")
        changes = db.execute("""SELECT venue, market, received>=? AS today, avg(spread),
               avg(bid*bid_size), avg(imbalance), count(*) FROM venues
               WHERE received>=? AND received<? AND problem IS NULL
               GROUP BY venue,market,today""", (span[0],span[0]-86400,span[1]))
        stats = {(r[0],r[1],r[2]):r[3:] for r in changes}
        for (venue,market,today), (spread,depth,bi,n) in stats.items():
            prev = stats.get((venue,market,0))
            if not today or not prev or min(n,prev[3])<30:
                continue
            notes.append(f"{venue} {market} vs prior day · spread {(spread-prev[0])*1e4:+.2f} bp "
                         f"· mean bid depth {depth/prev[1]-1:+.1%} · mean imbalance {bi-prev[2]:+.3f}")
            if depth < .5*prev[1] or spread > 2*prev[0]:
                ideas.append(f"Inspect {venue} {market} execution change over {n} books. "
                             "Depth halved or spread doubled versus yesterday.")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='shadows'").fetchone():
        for trial,started,raw in db.execute("SELECT trial,started,state FROM shadows"):
            s = json.loads(raw)
            if s["last"] and s["last"]<span[1] and started<span[1]:
                status = milestone(s["last"]-started, s["closes"])
                notes.append(f"Shadow {trial} · last mark ${s['equity']:.2f} · {s['closes']} closes · {status}")
    for row in db.execute("SELECT * FROM daily WHERE day=?", (str(day),)):
        s = json.loads(row["state"])
        notes.append(f"{row['account']} · last marked ${s['equity']:.2f} ({s['equity']-s['opening']:+.2f}) "
                     f"· cash ${s['cash']:.2f} · realized to date {s['realized']:+.2f}")
    if events["failed"] or events["risk"]:
        ideas.append(f"Audit {events['failed']} failed liquid fills and {events['risk']} risk blocks "
                     "against recorded bid and ask sizes.")
    return notes


def compose(db, benchmark, liquid, day):
    start = datetime.combine(day, time.min, UTC).timestamp()
    span = (start, start + 86400)
    lines = [f"Paper desk · {day} UTC"]
    ideas = []
    for name, path, review in [("Benchmarks", benchmark, benchmark_review),
                                ("Liquid markets", liquid, liquid_review)]:
        try:
            with reader(path) as source:
                lines += review(source, day, span, ideas)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            lines.append(f"{name} · data unavailable")
    evidence = json.loads(Path(__file__).with_name("evidence.json").read_text())
    lines.append(f"Historical Phase 6 · {evidence['decisions']} · {len(evidence['qualified'])} eligible for shadow")
    lines.append(f"{evidence['issues']['multiplicity']} missed adjusted significance. "
                 f"{evidence['issues']['nonpositive expectancy or cost stress']} failed expectancy or cost stress. "
                 "Generation closed. No new release requested.")
    lines.append("Historical calibration error · " + " · ".join(
        f"{v['model']} {v['horizon']}h {v['ece']:.1%}" for v in evidence["calibration"]))
    lines.append("L = logistic, H = histogram boosting. Prospective calibration unknown.")
    lines.append("Estimated monthly costs · hosting $4–6 if approved · free feeds and local AI $0")
    trials = list(db.execute("SELECT * FROM decisions ORDER BY decided DESC"))
    results = [json.loads(row["result"]) for row in trials]
    passed = sum(r["status"] == "accepted" for r in results)
    lines.append(f"Phase 5 registry · Research to date · {len(results)} decisions · {passed} accepted for review · "
                 f"{len(results)-passed} rejected")
    reasons = Counter(reason for r in results for reason in r["reasons"])
    if reasons:
        reason, count = reasons.most_common(1)[0]
        lines.append(f"Most frequent finding · {reason} ({count})")
        ideas.append(f"Investigate {count} cases of {reason} on development data only. Reserve a new holdout.")
    for row, outcome in list(zip(trials, results))[:6]:
        candidate = json.loads(row["plan"])["candidate"]
        rule = candidate["rule"]
        p = f"adjusted p {outcome['p_adjusted']:.4g}" if "p_adjusted" in outcome else "no validation score"
        lines.append(f"{row['symbol']} {rule['lookback']}d {candidate['hypothesis']} · "
                     f"{outcome['status']} · {p}")
    events = list(db.execute("SELECT kind, detail FROM events WHERE kind!='validation opened' ORDER BY id DESC LIMIT 2"))
    lines.extend(f"Latest desk issue · {r[0]} · {r[1]}" for r in events)
    lines.append("Proposals only · independent validation and explicit approval required")
    lines.extend(f"{i}. {text}" for i, text in enumerate(ideas[:3], 1))
    if not ideas:
        lines.append("Insufficient evidence for a change.")
    return "\n".join(lines) + "\n"
