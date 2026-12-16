"""Read-only valuations and durable UTC summaries for the live simulator."""
import json
import shutil
from datetime import UTC, datetime
from decimal import Decimal as D

from .wall import stopped
from .history import Observation
from .portfolio import Rules, dump, equity, fill_terms, get, portfolios


def stored_rules(db):
    values = get(db, "rules", {})
    return Rules(**{k: D(v) if isinstance(v, str) else v for k, v in values.items()})


def position_value(db, mint, pos, now, rules):
    """Never count a stale or unfundable full-position exit as spendable cash."""
    qty, mark = D(pos["qty"]), D(pos["mark"])
    tick = db.execute("""SELECT trade_time,depth,price,stamp FROM ticks WHERE mint=?
                         ORDER BY trade_time DESC LIMIT 1""", (mint,)).fetchone()
    value = qty * mark
    if not tick or not 0 <= now - tick["trade_time"] <= 120:
        return "stale", value, None
    if tick["stamp"] != pos["updated"] or D(tick["price"]) != mark:
        return "unverified mark", value, None
    source = db.execute("SELECT polled,last_error FROM launches WHERE mint=?", (mint,)).fetchone()
    if source and source["last_error"] and (source["polled"] or 0) >= tick["stamp"]:
        return "quote unavailable", value, None
    depth = None if tick["depth"] is None else D(tick["depth"])
    bar = Observation(datetime.fromtimestamp(tick["stamp"], UTC), mark, mint, depth)
    terms = fill_terms(bar, None, qty, rules)
    if isinstance(terms, str):
        return terms, value, None
    price, size, fee = terms
    net = price * size - fee
    if net <= 0:
        return "fees exceed proceeds", value, None
    return "eligible", value, net


def valuation(db, state, now, rules):
    executable = D(state["cash"])
    stale = blocked = D(0)
    details = {}
    for mint, position in state["positions"].items():
        reason, gross, net = position_value(db, mint, position, now, rules)
        if net is not None:
            executable += net
        elif reason == "stale":
            stale += gross
        else:
            blocked += gross
        details[mint] = {"exit_status": reason, "exit_net": None if net is None else str(net)}
    return {"executable": str(executable), "stale_value": str(stale),
            "blocked_value": str(blocked)}, details


def snapshot(db, now):
    rules = stored_rules(db)
    result = {}
    for name, state in portfolios(db).items():
        result[name] = dict(valuation(db, state, now, rules)[0], marked=str(equity(state)),
                            cash=state["cash"], realized=state["realized"], wins=state["wins"],
                            closed=state["closed"], open=len(state["positions"]))
    return result


def record_cycle(db, started, opening, summary):
    """One evolving row per UTC day. Never backfill missing days with flat returns."""
    stamp = summary["completed"]
    day = datetime.fromtimestamp(stamp, UTC).date().isoformat()
    row = db.execute("SELECT payload FROM daily WHERE day=?", (day,)).fetchone()
    daily = json.loads(row[0]) if row else dict(day=day, first=started, opening=opening,
        cycles=0, errors=0, attempts=0, accepted=0, longest_gap=0)
    daily["longest_gap"] = max(daily["longest_gap"], started - daily.get("last", started))
    daily["cycles"] += 1
    for key in ("errors", "attempts", "accepted"):
        daily[key] += summary[key]
    daily["last"] = stamp
    daily["accounts"] = {}
    for name, current in snapshot(db, stamp).items():
        initial = daily["opening"][name]
        daily["accounts"][name] = dict(current,
            change=str(D(current["marked"]) - D(initial["marked"])),
            realized_change=str(D(current["realized"]) - D(initial["realized"])),
            closes=current["closed"] - initial["closed"], daily_wins=current["wins"] - initial["wins"])
    db.execute("INSERT OR REPLACE INTO daily VALUES (?,?)", (day, dump(daily)))


def system_health(db, now):
    interval = get(db, "interval", 60)
    last = get(db, "heartbeat", 0)
    trade = get(db, "last_trade_seen", get(db, "last_observation", 0))
    path = db.execute("PRAGMA database_list").fetchone()[2]
    free = shutil.disk_usage(path).free if path else None
    flags = []
    if stopped():
        flags.append("Operator stop · paper fills frozen")
    if not get(db, "running", False):
        flags.append("Runner stopped")
    elif now - max(last, get(db, "started", 0)) > max(180, 3 * interval):
        flags.append("Runner heartbeat overdue")
    if now - get(db, "discovery", 0) > max(180, 3 * interval):
        flags.append("Launch feed delayed")
    if not 0 <= now - trade <= 120:
        flags.append("No fresh observations")
    if free is not None and free < 512 * 1024**2:
        flags.append("Less than 512 MiB free")
    if get(db, "backup_error"):
        flags.append("Backup failed")
    return dict(alerts=flags, free_bytes=free, last_trade=trade, stale=not 0 <= now - trade <= 120,
                last_backup=get(db, "last_backup"),
                last_restart=get(db, "last_restart"), gecko_blocked=get(db, "gecko_blocked"),
                auth_mode="private" if get(db, "protected", False) else "local")


def daily_rows(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='daily' AND type='table'").fetchone():
        return []
    return [json.loads(row[0]) for row in db.execute(
        "SELECT payload FROM daily ORDER BY day DESC LIMIT 31")]


def refresh_stats(db):
    """Count from indexed event history once per cycle, never on each phone refresh."""
    return dict(db.execute("""SELECT count(*) AS quotes, count(DISTINCT mint) AS sampled,
                             count(depth) AS liquid FROM ticks""").fetchone())
