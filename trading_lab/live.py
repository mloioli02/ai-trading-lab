"""One process for bounded, free public data collection and a local dashboard."""

import argparse
import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal as D
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError

from .__main__ import decimal_arg
from . import survival
from .wall import stopped
from .feeds import Batch, GECKO, supplement
from .history import enrich, parse_time
from .portfolio import (Rules, connect, dump, expire_entries, get, observe, portfolios, put,
                        unavailable_exit)
from .reporting import record_cycle, refresh_stats, snapshot as portfolio_snapshot
from .pump import DEX, PUMP, launches, read_json, snapshot

FEED_ERRORS = (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def incident(db, source, detail):
    with db:
        db.execute("INSERT INTO incidents VALUES (?,?,?)", (time.time(), source, str(detail)[:300]))


def retry_delay(error, now, failures):
    delay = min(1800, 60 * 2 ** min(5, failures))
    if isinstance(error, HTTPError):
        if error.code == 402:
            return 86400
        header = (error.headers or {}).get("Retry-After")
        if header:
            try:
                seconds = int(header) if header.isdigit() else parsedate_to_datetime(header).timestamp() - now
                delay = max(delay, seconds)
            except (TypeError, ValueError, OverflowError):
                pass
    return delay


class Backoff(ValueError):
    pass


class Reader:
    """Pace HTTPS requests across restarts and isolate outages by provider."""

    def __init__(self, db):
        self.db = db

    def fetch(self, url):
        host = "pump" if url.startswith(PUMP + "/") else "gecko" if url.startswith(GECKO) else "dex"
        interval = 7 if host == "gecko" else 2
        now = time.time()
        wait = get(self.db, host + "_blocked", 0) - now
        if wait > 0:
            raise Backoff(f"{host} backoff active for {int(wait)+1}s")
        time.sleep(max(0, min(interval, get(self.db, host + "_next", 0) - now)))
        with self.db:
            put(self.db, host + "_next", time.time() + interval)
        try:
            result = read_json(url)
        except (OSError, HTTPException) as error:
            if isinstance(error, HTTPError) and error.code in (400, 401, 403, 404):
                if error.code in (400, 404) or url.endswith("/screener.json"):
                    raise
            failures = get(self.db, host + "_failures", 0)
            with self.db:
                put(self.db, host + "_blocked", time.time() + retry_delay(error, time.time(), failures))
                put(self.db, host + "_failures", failures + 1)
            raise
        with self.db:
            put(self.db, host + "_failures", 0)
        return result


def discover(db, fetch):
    now = time.time()
    cursor = get(db, "cursor")
    url = f"{PUMP}/events/since.json?kinds=create"
    if cursor is not None:
        if now - cursor < 3500:
            url += f"&since={cursor}"
        else:
            incident(db, "discovery", "cursor outside retention window, restarting with recent launches")
    page = launches(fetch(url))
    stamp = parse_time(page["as_of"]).timestamp()
    if not 0 <= time.time() - stamp <= 180:
        raise ValueError("stale or future launch page")
    next_cursor = int(page["next_since"])
    if next_cursor > stamp + 1 or (cursor and next_cursor < cursor):
        raise ValueError("invalid discovery cursor")
    with db:
        count = 0
        for mint, item in page["launches"].items():
            born = parse_time(item["launched_at"]).timestamp()
            db.execute("INSERT OR IGNORE INTO considered VALUES(?,?,?,?)",(mint,born,stamp,dump(item)))
            cap = item.get("market_cap_usd_at_scan")
            count += db.execute("""INSERT OR IGNORE INTO launches(mint,born,record,cap)
                     VALUES (?,?,?,?)""", (mint, born, dump(item), float(cap) if cap else None)).rowcount
        put(db, "seen", get(db, "seen", 0) + count)
        put(db, "cursor", next_cursor)
        put(db, "backlog", page["more"])
        put(db, "discovery", stamp)
        db.execute("DELETE FROM launches WHERE born<? AND selected IS NULL", (now - 7200,))


def watchlist(db, now, limit):
    """Hold a sample for ten minutes. Prefer active positions, then due follow-ups."""
    pinned = set()
    for account in portfolios(db).values():
        pinned.update(account["positions"])
        pinned.update(account["pending"])
    due = db.execute("""SELECT DISTINCT mint FROM journal WHERE kind IN ('veto','reject')
        AND ((after_5m IS NULL AND ?-stamp BETWEEN 300 AND 420)
         OR (after_30m IS NULL AND ?-stamp BETWEEN 1800 AND 1920)) ORDER BY mint""",
                     (now, now)).fetchall()
    selected = list(sorted(pinned))
    for row in due:
        if row[0] not in selected and len(selected) < max(limit, len(pinned) + 2):
            selected.append(row[0])
    for row in db.execute("""SELECT mint FROM launches WHERE selected>? AND born>?
                            AND (last_error IS NULL OR selected>?)
                            ORDER BY polled, mint""", (now - 600, now - 1800, now - 120)):
        if row[0] not in selected and len(selected) < limit:
            selected.append(row[0])
    with db:
        for row in db.execute("""SELECT mint FROM launches WHERE selected IS NULL AND born>=?
                ORDER BY cap DESC, born DESC, mint LIMIT ?""", (now - 900, limit)):
            if len(selected) >= limit:
                break
            selected.append(row[0])
            db.execute("UPDATE launches SET selected=? WHERE mint=?", (now, row[0]))
        put(db, "watching", len(selected))
    return selected


def sample(db, fetch, mint, screen, rules, batch=None, *, observe_only=False):
    row = db.execute("SELECT record FROM launches WHERE mint=?", (mint,)).fetchone()
    launch = json.loads(row[0])
    alternate = False
    try:
        quote = fetch(f"{PUMP}/now/{mint}.json")
    except (OSError, HTTPException, Backoff) as exc:
        if not batch or mint not in batch.pairs or batch.remaining <= 0:
            raise
        incident(db, "pump", exc)
        quote = batch.alternate(mint)
        alternate = True
    if (not alternate and batch and mint in batch.pairs and batch.remaining > 0
            and quote.get("mint") == mint and quote.get("price_source") == "live"
            and quote.get("price_usd") and quote.get("last_trade")
            and (datetime.now(UTC) - parse_time(quote["last_trade"])).total_seconds() > 120):
        quote = batch.alternate(mint)
        alternate = True
    pair = batch.pairs.get(mint) if batch else None
    pairs = []
    if pair and (datetime.now(UTC) - batch.scanned).total_seconds() <= 60:
        pairs = [pair]
    elif quote.get("price_usd"):
        try:
            pairs = fetch(f"{DEX}/{mint}")
        except FEED_ERRORS as exc:
            incident(db, "dex", exc)
    received = datetime.now(UTC)
    data = snapshot(launch, quote, pairs, screen, received)
    if alternate:
        data["source"] = "geckoterminal"
    if data.get("liquidity_usd") is not None:
        data["depth_source"] = "dexscreener"
    elif batch and (received - batch.scanned).total_seconds() <= 60:
        supplement(data, pair, batch.pools.get(mint))
    bar = enrich(data, received, D(data["close"]))
    if "depth_source" in data:
        bar.features["depth_source"] = data["depth_source"]
    if pair:
        flows = (pair.get("txns") or {}).get("m5") or {}
        if all(type(flows.get(k)) is int and flows[k]>=0 for k in ("buys","sells")):
            bar.features.update(buys_5m=flows["buys"], sells_5m=flows["sells"],
                                trades_5m=flows["buys"]+flows["sells"])
    if observe_only:
        return bar
    if not observe(db, bar, rules):
        raise ValueError("repeated or older last trade")
    return bar


def cycle(db, fetch, rules, limit):
    started = time.time()
    with db:
        put(db, "started", started)
        put(db, "rules", vars(rules))
    opening = portfolio_snapshot(db, started)
    if not stopped():
        expire_entries(db, started)
    try:
        discover(db, fetch)
    except FEED_ERRORS as exc:
        incident(db, "discovery", exc)
    selected = watchlist(db, time.time(), limit)
    screen = {}
    if selected:
        try:
            screen = fetch(f"{PUMP}/screener.json")
        except FEED_ERRORS as exc:
            incident(db, "screener", exc)
    batch = Batch(fetch, selected, lambda source, exc: incident(db, source, exc))
    accepted = 0
    for mint in selected:
        error, bar, outage = None, None, False
        try:
            bar = sample(db, fetch, mint, screen, rules, batch)
            accepted += 1
        except FEED_ERRORS as exc:
            outage = isinstance(exc,(OSError,HTTPException,Backoff))
            error = str(exc)[:240]
            incident(db, mint, error)
            if not stopped():
                unavailable_exit(db, mint, time.time(), error)
        survival.note(db,mint,time.time(),bar,rules,error,outage)
        with db:
            db.execute("UPDATE launches SET polled=?,last_error=? WHERE mint=?", (time.time(), error, mint))
            put(db, "heartbeat", time.time())
    for mint in survival.due(db,time.time(),selected):
        try:
            bar = sample(db,fetch,mint,screen,rules,observe_only=True)
        except FEED_ERRORS as exc:
            survival.note(db,mint,time.time(),None,rules,str(exc)[:240],isinstance(exc,(OSError,HTTPException,Backoff)))
        else:
            survival.note(db,mint,time.time(),bar,rules)
    errors = db.execute("SELECT count(*) FROM incidents WHERE stamp>=?", (started,)).fetchone()[0]
    summary = {"accepted": accepted, "attempts": len(selected), "errors": errors,
               "completed": time.time(), "seen": get(db, "seen", 0)}
    with db:
        record_cycle(db, started, opening, summary)
        put(db, "coverage", refresh_stats(db))
        put(db, "last_cycle", summary)
        put(db, "heartbeat", time.time())
        put(db, "attempts", get(db, "attempts", 0) + len(selected))
        db.execute("DELETE FROM incidents WHERE rowid <= (SELECT MAX(rowid)-2000 FROM incidents)")
    print(dump(summary), flush=True)
    return summary


def run(path, rules, interval, limit, cycles, port):
    from .dashboard import server
    with closing(connect(path)) as db, server(path, port) as http:
        worker = Thread(target=http.serve_forever, daemon=True)
        worker.start()
        print(f"Paper trading only · http://127.0.0.1:{http.server_port} · {path}", flush=True)
        reader = Reader(db)
        with db:
            put(db, "protected", bool(os.getenv("LAB_PASSWORD_FILE")))
            put(db, "last_restart", time.time())
            put(db, "interval", interval)
            put(db, "running", True)
        try:
            count = 0
            while not cycles or count < cycles:
                start = time.monotonic()
                try:
                    cycle(db, reader.fetch, rules, limit)
                except FEED_ERRORS as exc:
                    incident(db, "cycle", exc)
                if os.getenv("LAB_CLOUD"):
                    from .cloud import maintain
                    maintain(db)
                count += 1
                if not cycles or count < cycles:
                    time.sleep(max(1, interval - (time.monotonic() - start)))
        finally:
            with db:
                put(db, "running", False)
            http.shutdown()
            worker.join()


def main():
    parser = argparse.ArgumentParser(prog="python3 -m trading_lab.live",
                                     description="Continuous local Pump.fun paper trading only")
    parser.add_argument("--db", type=Path, default=Path("runs/live.sqlite3"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--interval", type=int, default=60, help="seconds per cycle, minimum 60")
    parser.add_argument("--watch", type=int, default=6, help="watch slots, 1–12, holdings always monitored")
    parser.add_argument("--cycles", type=int, default=0, help="stop after N cycles, 0 runs until Ctrl+C")
    for flag, default in [("position-pct", "8"), ("stop-pct", "6"), ("trail-pct", "5"),
                          ("activation-pct", "6"), ("fee-bps", "100"), ("slippage-bps", "50"),
                          ("fixed-fee-usd", "0.01"), ("max-liquidity-pct", "1")]:
        parser.add_argument("--" + flag, type=decimal_arg, default=default)
    parser.add_argument("--latency", type=int, default=2, help="minimum seconds to a subsequent trade")
    parser.add_argument("--memory-off", action="store_true")
    args = parser.parse_args()
    if args.interval < 60 or not 1 <= args.watch <= 12 or args.cycles < 0 or not 0 <= args.port <= 65535:
        parser.error("invalid interval, watch count, cycles or port")
    try:
        rules = Rules(allocation=args.position_pct / 100, stop=args.stop_pct / 100,
                      trail=args.trail_pct / 100, activation=args.activation_pct / 100,
                      fee=args.fee_bps / 10000, fixed=args.fixed_fee_usd,
                      slippage=args.slippage_bps / 10000, participation=args.max_liquidity_pct / 100,
                      latency=args.latency, memory=not args.memory_off)
        run(args.db, rules, args.interval, args.watch, args.cycles, args.port)
    except KeyboardInterrupt:
        print("Paper state saved.")
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
