"""Permanent trial log. Freeze all plans before reading any final observations."""
import json
import sqlite3
from datetime import UTC, datetime

from .datasets import CRYPTO, canonical, digest, load
from .gauntlet import forward, judge
from .research import propose
from .verification import challenge, inspect_data


def registry(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS studies(
            family INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT UNIQUE, manifest TEXT,
            plans TEXT, frozen TEXT);
        CREATE TABLE IF NOT EXISTS decisions(
            id TEXT PRIMARY KEY, symbol TEXT, plan TEXT, result TEXT, decided TEXT);
        CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY, stamp TEXT, kind TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS briefs(day TEXT PRIMARY KEY, body TEXT);
    """)
    for table in ("studies", "decisions", "events", "briefs"):
        for verb in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS immutable_{table}_{verb} BEFORE {verb}
                       ON {table} BEGIN SELECT RAISE(ABORT, 'append only'); END""")
    db.execute("PRAGMA recursive_triggers=ON")
    return db


def now():
    return datetime.now(UTC).isoformat()


def event(db, kind, detail):
    with db:
        db.execute("INSERT INTO events(stamp,kind,detail) VALUES(?,?,?)", (now(), kind, str(detail)[:500]))


def prepare(base, manifest):
    dev = load(base, manifest, "development")
    n = inspect_data(manifest, dev)
    plans = []
    for candidate in propose(base.name, manifest["kind"], dev[:n]):
        review = challenge(candidate, manifest, dev)
        folds = forward(candidate["rule"], dev, manifest["kind"]) if not review["issues"] else []
        if manifest["kind"] != "crypto":
            review["issues"].append("equity provenance not independently attested")
        plans.append(dict(candidate=candidate, review=review, folds=folds))
    return plans, dev


def qualify(plan):
    reasons = list(plan["review"]["issues"])
    folds = plan["folds"]
    if len(folds) != 3 or sum(f["net"] > 0 for f in folds) < 2 or sum(f["net"] for f in folds) <= 0:
        reasons.append("weak walk-forward evidence")
    if any(f["blocked"] or f["stranded"] for f in folds):
        reasons.append("capacity or exit failure")
    return reasons


def run_studies(db, history):
    """Single writer. Fail closed on interrupted trials instead of reusing a holdout."""
    work = []
    for base in sorted(history.glob("*/manifest.json")):
        symbol = base.parent.name
        old = db.execute("SELECT * FROM studies WHERE symbol=?", (symbol,)).fetchone()
        if old:
            for plan in json.loads(old["plans"]):
                key = digest(plan)
                if not db.execute("SELECT 1 FROM decisions WHERE id=?", (key,)).fetchone():
                    record(db, symbol, plan, dict(status="rejected", reasons=["interrupted sealed study"]))
            continue
        try:
            manifest = json.loads(base.read_text())
            if manifest["symbol"] != symbol:
                raise ValueError("symbol mismatch")
            plans, dev = prepare(base.parent, manifest)
        except (ValueError, IndexError, TypeError, OSError, KeyError) as exc:
            event(db, "quality rejection", f"{symbol}: {exc}")
            continue
        with db:
            family = db.execute("INSERT INTO studies(symbol,manifest,plans,frozen) VALUES(?,?,?,?)",
                                (symbol, canonical(manifest), canonical(plans), now())).lastrowid
        work.append((base.parent, family, manifest, plans, dev))
    for base, family, manifest, plans, dev in work:
        holdout = None
        for plan in plans:
            reasons = qualify(plan)
            result = dict(status="rejected", reasons=reasons)
            if not reasons:
                try:
                    if holdout is None:
                        event(db, "validation opened", base.name)
                        holdout = load(base, manifest, "validation")
                    result = judge(plan["candidate"], plan["review"], plan["folds"], dev, holdout,
                                   manifest["kind"], family)
                except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
                    result = dict(status="rejected", reasons=["validation quality: " + str(exc)])
            record(db, base.name, plan, result)


def record(db, symbol, plan, result):
    with db:
        db.execute("INSERT INTO decisions VALUES(?,?,?,?,?)",
                   (digest(plan), symbol, canonical(plan), canonical(result), now()))


def authorize(root, controls, identifier, confirmation):
    """Human CLI only. Independently reproduce a pass before creating a read-only release."""
    if confirmation != "APPROVE " + identifier or len(identifier) != 64:
        raise ValueError("explicit trial-specific approval required")
    db = sqlite3.connect((root / "registry.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    try:
        row = db.execute("""SELECT d.symbol,d.plan,d.result,s.manifest,s.family FROM decisions d
                            JOIN studies s ON d.symbol=s.symbol WHERE d.id=?""", (identifier,)).fetchone()
    finally:
        db.close()
    if not row or row[0] not in CRYPTO or json.loads(row[2])["status"] != "accepted":
        raise ValueError("no accepted liquid strategy")
    symbol, raw, result, frozen, family = row
    base = root / "history" / symbol
    manifest = json.loads(frozen)
    plans, dev = prepare(base, manifest)
    plan = json.loads(raw)
    if digest(plan) != identifier or plan not in plans or qualify(plan):
        raise ValueError("independent reproduction failed")
    repeat = judge(plan["candidate"], plan["review"], plan["folds"], dev,
                   load(base, manifest, "validation"), "crypto", family)
    if canonical(repeat) != result or repeat["status"] != "accepted":
        raise ValueError("validation mismatch")
    rule = plan["candidate"]["rule"]
    controls.mkdir(parents=True, exist_ok=True)
    destination = controls / (symbol + "-v" + str(rule["version"]) + ".json")
    with destination.open("x") as out:
        out.write(canonical(dict(rule=rule, trial=identifier, approved=now(), fingerprint=digest(rule))))
    destination.chmod(0o444)
    return destination


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Read private trial IDs, verdicts and rejection reasons.")
    parser.add_argument("--root", type=Path, default=Path("runs/desk"))
    path = parser.parse_args().root / "registry.sqlite3"
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        for key, raw, outcome in db.execute("SELECT id,plan,result FROM decisions ORDER BY decided"):
            candidate = json.loads(raw)["candidate"]
            rule = candidate["rule"]
            result = json.loads(outcome)
            print(key, rule["market"], rule["lookback"], candidate["hypothesis"],
                  result["status"], ", ".join(result["reasons"]))
    finally:
        db.close()
