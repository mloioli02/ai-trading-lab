"""Isolated prospective paper ledgers. No model loader, order client or promotion path."""
import argparse
import hashlib
import json
import math
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import wall
from .datasets import CRYPTO, canonical, digest

# Only reviewed, versioned code may supply a frozen spec and a pure signal function.
# No trial from generation one met the gates. Never load executable code from SQLite.
RELEASES = {}
COSTS = dict(venue="coinbase", taker=.006, slip=.001, minimum=5., delay=2)


def evidence():
    return json.loads(Path(__file__).with_name("evidence.json").read_text())


def fingerprint(spec, signal):
    if (spec["market"] not in CRYPTO or spec["costs"] != COSTS
            or not all(spec[k] for k in ("commit", "manifest", "features", "parameters", "weights_or_schedule"))):
        raise ValueError("incomplete shadow specification")
    files = {str(p.name): hashlib.sha256(p.read_bytes()).hexdigest() for p in
             (Path(__file__), Path(wall.__file__), Path(signal.__code__.co_filename))}
    return digest(dict(spec=spec, code=files, function=signal.__qualname__))


def verified(trial):
    if trial not in RELEASES or trial not in evidence()["qualified"]:
        raise ValueError("no verified shadow release")
    spec, signal, seal = RELEASES[trial]
    if spec["id"] != trial or fingerprint(spec, signal) != seal:
        raise ValueError("changed shadow release")
    return spec, signal, seal


def review(elapsed, closes):
    if elapsed >= 90 * 86400 and closes >= 100:
        return "stronger review due"
    if elapsed >= 60 * 86400 and closes >= 50:
        return "initial review due"
    return "collecting"


def enroll(db, trial):
    spec, _, seal = verified(trial)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS shadows
            (trial TEXT PRIMARY KEY, seal TEXT UNIQUE, spec TEXT, started REAL, state TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS shadow_events
            (trial TEXT, received REAL, event TEXT, detail TEXT)""")
        state = dict(cash=100., units=0., basis=0., equity=100., realized=0., closes=0,
                     last=0., pending=None, day=None, fees=0.)
        db.execute("INSERT OR IGNORE INTO shadows VALUES(?,?,?,?,?)",
                   (trial, seal, canonical(spec), time.time(), canonical(state)))
        row = db.execute("SELECT seal,spec FROM shadows WHERE trial=?", (trial,)).fetchone()
        if not row or tuple(row) != (seal, canonical(spec)):
            raise ValueError("immutable shadow changed")


def observe(db, controls, market, tick):
    """Only called with a new, verified Coinbase book. Caller owns the transaction."""
    if not RELEASES or wall.stopped(controls):
        return
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='shadows'").fetchone():
        return
    stamp, now, bid, ask, bs, size = tick
    for trial, seal, config, started, raw in db.execute("SELECT * FROM shadows"):
        spec, signal, expected = verified(trial)
        if (expected, canonical(spec)) != (seal, config):
            raise ValueError("changed shadow ledger")
        s = json.loads(raw)
        if market != spec["market"] or stamp <= max(started, s["last"]):
            continue
        day = int(now // 86400)
        if day != s["day"]:
            s.update(day=day, opening=s["equity"], halted=False)
        value = s["units"] * bid
        if wall.exit_required(s["cash"] + value, value, s["opening"]):
            s["halted"] = True
        # A reviewed adapter gets immutable observations, no portfolio or database handle.
        target = signal(market, tuple(tick))
        if target is not None and (not math.isfinite(target) or not 0 <= target <= wall.ALLOCATION):
            raise ValueError("invalid shadow allocation")
        order = s["pending"]
        event = detail = None
        if order and stamp >= order["time"] + COSTS["delay"]:
            buy = order["side"] == "buy"
            amount = order["amount"] if buy else value
            reason = wall.check(order["side"], amount, s["cash"], value, s["opening"],
                                ask*size if buy else bid*bs, time.time()-stamp,
                                (ask-bid)/bid, kill=wall.stopped(controls))
            if amount < COSTS["minimum"]:
                reason = "below minimum"
            if buy and (s["halted"] or now-order["time"] > 180 or day != order["day"]
                        or not target or amount > target*s["cash"]):
                reason = "withdrawn or expired"
            if reason:
                event, detail = "failed", reason
                if buy:
                    s["pending"] = None
            else:
                px = ask*(1+COSTS["slip"]) if buy else bid*(1-COSTS["slip"])
                units = amount/(px*(1+COSTS["taker"])) if buy else s["units"]
                fee = units*px*COSTS["taker"]
                if buy:
                    s.update(cash=s["cash"]-amount, units=units, basis=amount)
                else:
                    net = units*px-fee
                    s.update(cash=s["cash"]+net, units=0., basis=0., closes=s["closes"]+1,
                             realized=s["realized"]+net-s["basis"])
                s.update(pending=None, fees=s["fees"]+fee)
                event, detail = order["side"], dict(units=units, price=px, fee=fee, order=order)
        elif not order:
            if value and (s["halted"] or target == 0):
                s["pending"] = dict(side="sell", time=now, day=day)
            elif not value and target and not s["halted"]:
                s["pending"] = dict(side="buy", time=now, day=day, amount=target*s["cash"])
        s.update(last=stamp, equity=s["cash"]+s["units"]*bid)
        db.execute("UPDATE shadows SET state=? WHERE trial=?", (canonical(s), trial))
        db.execute("INSERT INTO shadow_events VALUES(?,?,?,?)",
                   (trial, now, event or "observation", canonical(dict(target=target, detail=detail, stamp=stamp))))


def start(path):
    qualified = evidence()["qualified"]
    if not qualified:
        return "NO STRATEGY QUALIFIED."
    for trial in qualified:
        verified(trial)
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw", uri=True)) as db:
        for trial in qualified:
            enroll(db, trial)
    return "Enrolled sealed paper shadows. Run the liquid collector."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", action="store_true", required=True)
    parser.add_argument("--db", type=Path, default=Path("runs/liquid/paper.sqlite3"))
    print(start(parser.parse_args().db))
