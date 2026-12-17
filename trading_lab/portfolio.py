"""Durable paper portfolios. No network calls or wallet capabilities."""

import json
import sqlite3
from dataclasses import asdict, dataclass
from decimal import Context, Decimal as D, ROUND_DOWN, localcontext
from pathlib import Path

from .engine import LOT, START, ZERO
from .history import Observation, parse_time
from .wall import stopped

NAMES = ("baseline", "memory", "conservative")
SCHEMA = """
CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS portfolios (name TEXT PRIMARY KEY, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runtime (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS launches (
 mint TEXT PRIMARY KEY, born REAL, record TEXT, cap REAL, selected REAL, polled REAL,
 last_error TEXT);
CREATE INDEX IF NOT EXISTS by_launch ON launches(born);
CREATE TABLE IF NOT EXISTS ticks (
 mint TEXT, stamp REAL, trade_time REAL, price TEXT, depth TEXT, features TEXT, streak INTEGER,
 PRIMARY KEY(mint,trade_time));
CREATE INDEX IF NOT EXISTS tick_coverage ON ticks(mint,depth);
CREATE TABLE IF NOT EXISTS journal (
 id INTEGER PRIMARY KEY, name TEXT, mint TEXT, stamp REAL, kind TEXT, reason TEXT,
 price TEXT, quantity TEXT, fee TEXT, pnl TEXT, facts TEXT, signal REAL,
 after_5m TEXT, after_30m TEXT);
CREATE INDEX IF NOT EXISTS by_kind ON journal(kind,stamp);
CREATE INDEX IF NOT EXISTS by_token ON journal(mint,kind,stamp);
CREATE VIEW IF NOT EXISTS losses AS SELECT * FROM journal
 WHERE kind='sell' AND CAST(pnl AS REAL)<0;
CREATE TABLE IF NOT EXISTS curve (
 stamp REAL, name TEXT, equity TEXT, cash TEXT, drawdown TEXT);
CREATE INDEX IF NOT EXISTS by_stamp ON curve(stamp);
CREATE TABLE IF NOT EXISTS incidents (stamp REAL, source TEXT, detail TEXT);
"""


def dump(value):
    return json.dumps(value, default=str, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class Rules:
    allocation: D = D(".08")
    stop: D = D(".06")
    trail: D = D(".05")
    activation: D = D(".06")
    fee: D = D(".01")
    fixed: D = D(".01")
    slippage: D = D(".005")
    participation: D = D(".01")
    latency: int = 2
    cooldown: int = 1800
    memory: bool = True

    def __post_init__(self):
        for value in (self.allocation, self.stop, self.trail, self.activation, self.participation):
            if not value.is_finite() or not ZERO < value <= 1:
                raise ValueError("size, thresholds and liquidity cap must be in (0, 100]%")
        for value in (self.fee, self.slippage):
            if not value.is_finite() or not ZERO <= value < 1:
                raise ValueError("fee and slippage must be in [0, 10000) bps")
        if not self.fixed.is_finite() or not ZERO <= self.fixed <= START:
            raise ValueError("invalid flat fee")
        if not 0 <= self.latency < 180 or self.cooldown < 1800:
            raise ValueError("latency must be 0–179 seconds and cooldown at least 30 minutes")


def get(db, key, default=None):
    row = db.execute("SELECT value FROM runtime WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(db, key, value):
    db.execute("INSERT OR REPLACE INTO runtime VALUES (?,?)", (key, dump(value)))


def connect(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    from .survival import SCHEMA as COHORT_SCHEMA
    db.executescript(SCHEMA + COHORT_SCHEMA)
    with db:
        for name in NAMES:
            db.execute("INSERT OR IGNORE INTO portfolios VALUES (?,?)", (name, dump({
                "cash": START, "peak": START, "max_dd": ZERO, "realized": ZERO,
                "wins": 0, "closed": 0, "halted": False, "positions": {},
                "pending": {}, "cooldown": {}})))
    return db


def portfolios(db):
    return {r["name"]: json.loads(r["state"]) for r in db.execute("SELECT * FROM portfolios")}


def equity(state):
    return D(state["cash"]) + sum(D(p["qty"]) * D(p["mark"]) for p in state["positions"].values())


def facts(bar):
    return {**bar.features, "liquidity_usd": None if bar.liquidity_usd is None else str(bar.liquidity_usd),
            "signal_price": str(bar.close)}


def pattern(values):
    """Missing features contribute neither agreement nor disagreement."""
    bands = {"age_seconds": (300, 900), "market_cap_usd": (10000, 50000),
             "liquidity_usd": (5000, 20000), "dev_sold_share_of_bought": (".1", ".75"),
             "top10_share": (".2", ".5"), "early_buy_share": (".15", ".5")}
    return {k: sum(D(values[k]) >= D(edge) for edge in edges)
            for k, edges in bands.items() if values.get(k) is not None}


def recall(db, mint, stamp, values):
    """Use the latest completed control trade per other mint. No memory feedback loop."""
    target = pattern(values)
    seen, matches, losses = set(), 0, 0
    if len(target) >= 3:
        for row in db.execute("""SELECT mint,facts,pnl FROM journal WHERE name='baseline'
                AND kind='sell' AND stamp<? AND mint<>? ORDER BY stamp DESC,id DESC LIMIT 500""",
                              (stamp, mint)):
            if row["mint"] in seen:
                continue
            seen.add(row["mint"])
            old = pattern(json.loads(row["facts"]))
            common = target.keys() & old.keys()
            if len(common) >= 3 and all(target[k] == old[k] for k in common):
                matches += 1
                losses += int(D(row["pnl"]) < 0)
    return assess(target, matches, losses)


def assess(target, matches, losses):
    if matches < 3:
        label = "insufficient history"
    elif 3 * losses >= 2 * matches:
        label = "high loss rate"
    elif 3 * losses <= matches:
        label = "low observed loss rate"
    else:
        label = "mixed history"
    count_label = "loss" if losses == 1 else "losses"
    explanation = f"{label} · {losses} {count_label} / {matches} similar mints · " + ", ".join(
        f"{k}={('low', 'mid', 'high')[v]}" for k, v in target.items())
    return label == "high loss rate", explanation


def journal(db, name, bar, kind, reason, *, price=None, qty=None, fee=None, pnl=None,
            signal=None, features=None):
    values = [price if price is not None else bar.close, qty, fee, pnl]
    db.execute("""INSERT INTO journal
        (name,mint,stamp,kind,reason,price,quantity,fee,pnl,facts,signal)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (name, bar.mint, bar.timestamp.timestamp(), kind, reason,
         *(None if v is None else str(v) for v in values),
         dump(features if features is not None else facts(bar)), signal))


def fill_terms(bar, size_usd, quantity, rules):
    """All-or-none approximation. Charge impact against a half-pool reserve."""
    buying = quantity is None
    if not bar.fill_allowed or bar.liquidity_usd is None or bar.liquidity_usd <= 0:
        return "no executable liquidity"
    notional = size_usd if buying else quantity * bar.close
    if notional > bar.liquidity_usd * rules.participation:
        return "liquidity cap"
    impact = rules.slippage + 2 * notional / bar.liquidity_usd
    if impact >= 1:
        return "excessive price impact"
    price = bar.close * (1 + impact if buying else 1 - impact)
    if buying:
        quantity = ((size_usd - rules.fixed) / (price * (1 + rules.fee))).quantize(
            LOT, rounding=ROUND_DOWN)
    if quantity <= ZERO:
        return "below one lot"
    fee = quantity * price * rules.fee + rules.fixed
    return price, quantity, fee


def attempt(db, name, state, bar, rules):
    mint, now = bar.mint, bar.timestamp.timestamp()
    order = state["pending"].get(mint)
    if not order:
        return
    buy = order["side"] == "buy"
    trade = parse_time(bar.features["last_trade"]).timestamp()
    cash = D(state["cash"])
    position = state["positions"].get(mint)
    if buy and (state["halted"] or now - order["time"] > 180):
        result = "halted or expired entry"
    elif trade <= order["time"] or trade < order["time"] + rules.latency:
        return
    else:
        allocation = min(rules.allocation, D(".04")) if name == "conservative" else rules.allocation
        budget = cash * allocation
        result = fill_terms(bar, budget, None if buy else D(position["qty"]), rules)
        if not isinstance(result, str):
            price, qty, fee = result
            if buy and (position or price * qty + fee > budget):
                result = "entry blocked"
            if not buy and cash + price * qty < fee:
                result = "fee exceeds available funds"
    if isinstance(result, str):
        journal(db, name, bar, "failed", order["side"] + " · " + result, signal=order["time"])
        if buy:
            del state["pending"][mint]
        return

    del state["pending"][mint]
    pnl = None
    if buy:
        cost = price * qty + fee
        state["cash"] = cash - cost
        state["positions"][mint] = {
            "entry": price, "qty": qty, "basis": cost, "opened": now, "mark": bar.close,
            "high": bar.close, "updated": now, "facts": order["facts"]}
    else:
        proceeds = qty * price - fee
        pnl = proceeds - D(position["basis"])
        state["cash"] = cash + proceeds
        state["realized"] = D(state["realized"]) + pnl
        state["closed"] += 1
        state["wins"] += int(pnl > ZERO)
        state["cooldown"][mint] = now + rules.cooldown
        del state["positions"][mint]
    journal(db, name, bar, order["side"], order["reason"], price=price, qty=qty,
            fee=fee, pnl=pnl, signal=order["time"], features=order["facts"])


def exit_reason(position, rules, now):
    mark, entry, high = (D(position[k]) for k in ("mark", "entry", "high"))
    if mark <= entry * (1 - rules.stop):
        return "stop loss"
    if high >= entry * (1 + rules.activation) and mark <= high * (1 - rules.trail):
        return "trailing stop"
    if now - position["opened"] >= 1800:
        return "30 minute time limit"
    return None


def advance(db, name, state, bar, streak, rules):
    mint, now = bar.mint, bar.timestamp.timestamp()
    attempt(db, name, state, bar, rules)
    positions, pending = state["positions"], state["pending"]
    state["cooldown"] = {k: v for k, v in state["cooldown"].items() if v > now}
    if mint in positions:
        p = positions[mint]
        p.update(mark=bar.close, high=max(D(p["high"]), bar.close), updated=now,
                 trade_time=parse_time(bar.features["last_trade"]).timestamp())

    value = equity(state)
    state["peak"] = max(D(state["peak"]), value)
    drawdown = 1 - value / state["peak"]
    state["max_dd"] = max(D(state["max_dd"]), drawdown)
    if drawdown >= (D(".025") if name == "conservative" else D(".05")):
        state["halted"] = True
    if state["halted"]:
        for key, p in positions.items():
            pending.setdefault(key, dict(side="sell", reason="drawdown", time=now, facts=p["facts"]))
    if mint in positions:
        reason = exit_reason(positions[mint], rules, now)
        if reason:
            pending.setdefault(mint, dict(side="sell", reason=reason, time=now,
                                          facts=positions[mint]["facts"]))
    elif (not state["halted"] and mint not in pending and mint not in state["cooldown"]
          and streak >= (3 if name == "conservative" else 1)
          and len(positions) + sum(o["side"] == "buy" for o in pending.values()) < 4):
        veto, reason = False, "rising close"
        if name == "memory" and rules.memory:
            veto, reason = recall(db, mint, now, facts(bar))
        if not bar.liquidity_usd or bar.liquidity_usd <= 0:
            journal(db, name, bar, "reject", "unavailable liquidity")
        elif veto:
            journal(db, name, bar, "veto", reason)
        else:
            pending[mint] = dict(side="buy", reason=reason, time=now, facts=facts(bar))
            journal(db, name, bar, "signal", reason)
    db.execute("UPDATE portfolios SET state=? WHERE name=?", (dump(state), name))
    db.execute("INSERT INTO curve VALUES (?,?,?,?,?)",
               (now, name, str(value), str(state["cash"]), str(drawdown)))


def unavailable_exit(db, mint, now, detail):
    """Keep the sell queued. There is no defensible price to attach to this attempt."""
    with db:
        for name, state in portfolios(db).items():
            order = state["pending"].get(mint)
            if order and order["side"] == "sell":
                db.execute("""INSERT INTO journal
                    (name,mint,stamp,kind,reason,facts,signal)
                    VALUES (?,?,?,'failed',?,?,?)""",
                    (name, mint, now, "sell · " + order["reason"] + " · " + detail,
                     dump(order["facts"]), order["time"]))


def expire_entries(db, now):
    """An unpriced token must not reserve a slot forever. Never expire exits."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        for name, state in portfolios(db).items():
            for mint, order in list(state["pending"].items()):
                if order["side"] == "buy" and now - order["time"] > 180:
                    del state["pending"][mint]
                    db.execute("""INSERT INTO journal
                        (name,mint,stamp,kind,reason,facts,signal)
                        VALUES (?,?,?,'failed','buy · expired without fresh fill',?,?)""",
                               (name, mint, now, dump(order["facts"]), order["time"]))
                    db.execute("UPDATE portfolios SET state=? WHERE name=?", (dump(state), name))


def observe(db, bar: Observation, rules: Rules):
    """Accept one fresh event exactly once across portfolios, even after a restart."""
    now = bar.timestamp.timestamp()
    trade = parse_time(bar.features["last_trade"]).timestamp()
    if not bar.mint or not bar.close.is_finite() or bar.close <= 0 or not 0 <= now - trade <= 120:
        raise ValueError("invalid or stale token observation")
    with db, localcontext(Context(prec=60)):
        db.execute("BEGIN IMMEDIATE")
        if stopped():
            raise ValueError("operator stop")
        previous = db.execute("""SELECT * FROM ticks WHERE mint=?
                              ORDER BY trade_time DESC LIMIT 1""", (bar.mint,)).fetchone()
        if previous and (trade <= previous["trade_time"] or now <= previous["stamp"]):
            return False
        if now < get(db, "last_observation", 0):
            raise ValueError("observation clock moved backwards")
        streak = 0
        if previous and now - previous["stamp"] <= 180 and bar.close > D(previous["price"]):
            streak = previous["streak"] + 1
        db.execute("INSERT INTO ticks VALUES (?,?,?,?,?,?,?)", (
            bar.mint, now, trade, str(bar.close),
            None if bar.liquidity_usd is None else str(bar.liquidity_usd), dump(bar.features), streak))
        for name, state in portfolios(db).items():
            advance(db, name, state, bar, streak, rules)
        for delay, column in [(300, "after_5m"), (1800, "after_30m")]:
            db.execute(f"""UPDATE journal SET {column}=? WHERE mint=? AND kind IN ('reject','veto')
                        AND stamp BETWEEN ? AND ? AND {column} IS NULL""",
                       (str(bar.close), bar.mint, now - delay - 120, min(now - delay, trade - delay)))
        put(db, "last_observation", now)
        put(db, "last_trade_seen", max(trade, get(db, "last_trade_seen", 0)))
        put(db, "rules", asdict(rules))
    return True
