"""Isolated paper execution. No agent, model, proposal or registry access."""
import argparse
import json
import math
import os
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path

from . import venues, shadow
from .datasets import CRYPTO, DAY, canonical, digest, fetch_days
from .live import retry_delay
from .probe import BASE
from .pump import read_json
from .wall import ALLOCATION, MAX_AGE, check, exit_required, stopped


def connect(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS books(market TEXT, stamp REAL, received REAL,
          bid REAL, ask REAL, bid_size REAL, ask_size REAL, PRIMARY KEY(market,stamp));
        CREATE TABLE IF NOT EXISTS daily(day TEXT, account TEXT, state TEXT, PRIMARY KEY(day,account));
        CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY, market TEXT, config TEXT, state TEXT);
        CREATE TABLE IF NOT EXISTS log(stamp REAL, market TEXT, account TEXT, kind TEXT, detail TEXT);
        CREATE INDEX IF NOT EXISTS log_time ON log(stamp);
        CREATE TABLE IF NOT EXISTS cooldown(id INTEGER PRIMARY KEY, until REAL, failures INTEGER);
    """)
    venues.schema(db)
    return db


def book(payload, received):
    stamp = datetime.fromisoformat(payload["time"])
    if stamp.tzinfo is None or payload.get("auction_mode") is not False:
        raise ValueError("unverified timestamp or trading mode")
    bid, ask = payload["bids"][0], payload["asks"][0]
    values = tuple(map(float, (bid[0], ask[0], bid[1], ask[1])))
    if not all(math.isfinite(x) and x > 0 for x in values) or values[0] >= values[1]:
        raise ValueError("invalid or crossed book")
    if not 0 <= received - stamp.timestamp() <= MAX_AGE:
        raise ValueError("stale or future book")
    return (stamp.timestamp(), received, *values)


def log(db, market, account, kind, detail):
    db.execute("INSERT INTO log VALUES (?,?,?,?,?)", (time.time(), market, account, kind, detail))


def release(controls, market):
    file = controls / (market + "-v1.json")
    if not file.exists():
        return None
    record = json.loads(file.read_text())
    rule = record["rule"]
    if (set(record) != {"rule", "trial", "approved", "fingerprint"} or len(record["trial"]) != 64
            or set(rule) != {"market", "version", "lookback", "direction", "lag"}
            or rule["market"] != market or rule["version"] != 1 or rule["lag"] != 2
            or type(rule["lookback"]) is not int or rule["lookback"] not in (7, 28)
            or rule["direction"] not in (-1, 1) or record["fingerprint"] != digest(rule)):
        raise ValueError("invalid operator release")
    return record


def advance(db, controls, record, tick, signal):
    """Only a human-released rule reaches this fixed interpreter and risk check."""
    stamp, now, bid, ask, bsize, asize = tick
    market = record["rule"]["market"]
    if market not in CRYPTO or stopped(controls) or release(controls, market) != record:
        raise ValueError("missing operator authority")
    key = market + "-v1"
    day = datetime.fromtimestamp(now, UTC).date().isoformat()
    row = db.execute("SELECT * FROM accounts WHERE id=?", (key,)).fetchone()
    if row and row["config"] != canonical(record):
        raise ValueError("immutable release changed")
    state = json.loads(row["state"]) if row else dict(cash=100., units=0., realized=0., basis=0.,
        equity=100., day=None, acted=None, pending=None, halted=False, last=0.)
    if stamp <= state["last"]:
        return
    if state["day"] != day:
        state.update(day=day, opening=state["equity"], halted=False)
        if state["pending"] and state["pending"]["side"] == "buy":
            state["pending"] = None
    cash, units = state["cash"], state["units"]
    value = units * bid
    risk = exit_required(cash + value, value, state["opening"])
    if risk:
        if not state["halted"]:
            log(db, market, key, "risk", risk)
        state["halted"] = True
        if not units:
            state["pending"] = None
    order = state["pending"]
    if order and stamp >= order["time"] + 2:
        buying = order["side"] == "buy"
        amount = cash * ALLOCATION if buying else value
        depth = ask * asize if buying else bid * bsize
        reason = check(order["side"], amount, cash, value, state["opening"], depth,
                       time.time() - stamp, (ask - bid) / bid, kill=stopped(controls))
        if buying and (now - order["time"] > 180 or state["halted"] or signal is not True):
            reason = "expired or withdrawn entry"
        if reason:
            log(db, market, key, "failed", reason)
            if buying:
                state["pending"] = None
        else:
            px = ask * 1.001 if buying else bid * .999
            if buying:
                qty = amount / (px * 1.006)
                state.update(cash=cash - amount, units=qty, basis=amount)
            else:
                qty = units
                net = qty * px * .994
                state.update(cash=cash + net, units=0., basis=0.,
                             realized=state["realized"] + net - state["basis"])
            log(db, market, key, order["side"], canonical(dict(price=px, units=qty,
                fee=qty * px * .006, signal=order["time"], book=stamp)))
            state["pending"] = None
    elif not order and (risk or state["acted"] != day):
        if (state["halted"] or signal is False) and units:
            state["pending"] = dict(side="sell", time=now)
        elif not units and signal is True and not state["halted"]:
            state["pending"] = dict(side="buy", time=now)
        state["acted"] = day
    state.update(equity=state["cash"] + state["units"] * bid, last=stamp)
    db.execute("INSERT OR REPLACE INTO daily VALUES(?,?,?)", (day, key, canonical(state)))
    db.execute("INSERT OR REPLACE INTO accounts VALUES(?,?,?,?)",
               (key, market, canonical(record), canonical(state)))


def poll(db, controls, cache, fetch=read_json):
    cooldown = db.execute("SELECT * FROM cooldown WHERE id=1").fetchone()
    if cooldown and time.time() < cooldown["until"]:
        return
    for market in CRYPTO:
        query = None
        try:
            today = datetime.now(UTC).date()
            record = release(controls, market)
            signal = None
            if record and not stopped(controls):
                rule = record["rule"]
                key = (today, record["fingerprint"])
                if key not in cache:
                    bars = fetch_days(market, today - DAY * (rule["lookback"] + 2), today - DAY, fetch)
                    cache[key] = rule["direction"] * (bars[-1].close / bars[0].close - 1) > 0
                    time.sleep(.5)
                signal = cache[key]
            query = time.time()
            data = fetch(BASE + market + "/book?level=1")
            tick = book(data, time.time())
            venues.capture(db,"coinbase",market,query,tick)
            query = None
            if datetime.fromtimestamp(tick[1], UTC).date() != today:
                raise ValueError("UTC rollover")
            with db:
                if record and stopped(controls):
                    log(db, market, None, "risk", "operator stop or unavailable controls")
                fresh = db.execute("INSERT OR IGNORE INTO books VALUES(?,?,?,?,?,?,?)",
                                   (market, *tick)).rowcount
                if fresh:
                    shadow.observe(db, controls, market, tick)
                if fresh and record and not stopped(controls):
                    advance(db, controls, record, tick, signal)
        except (OSError, HTTPException, ValueError, KeyError, TypeError, IndexError, OverflowError) as exc:
            if query is not None:
                venues.capture(db,"coinbase",market,query,problem=str(exc)[:120])
            with db:
                log(db, market, None, "unavailable", str(exc)[:180])
                if isinstance(exc, (OSError, HTTPException)):
                    failures = cooldown["failures"] if cooldown else 0
                    delay = retry_delay(exc, time.time(), failures)
                    db.execute("INSERT OR REPLACE INTO cooldown VALUES(1,?,?)",
                               (time.time() + delay, failures + 1))
                    return
        time.sleep(.5)
    with db:
        db.execute("DELETE FROM cooldown")
        db.execute("DELETE FROM books WHERE received<?", (time.time() - 30 * 86400,))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("runs/liquid/paper.sqlite3"))
    parser.add_argument("--controls", type=Path, default=Path(os.getenv("LAB_CONTROLS", "controls")))
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    cache = {}
    with closing(connect(args.db)) as db:
        while True:
            if os.getenv("LAB_PULSE"):
                Path(os.environ["LAB_PULSE"]).touch()
            poll(db, args.controls, cache)
            venues.monitor(db, read_json)
            if args.once:
                return
            time.sleep(60)


if __name__ == "__main__":
    main()
