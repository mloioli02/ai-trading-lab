"""Bounded keyless coverage audit. Never writes the trading database."""
import json
import math
import statistics
import time
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPException

from .feeds import BATCH, GECKO, gecko_pools, pair_map, positive, supplement
from .history import parse_time
from .pump import PUMP, launches, read_json, snapshot

BASE = "https://api.exchange.coinbase.com/products/"
SYMBOLS = ("BTC", "ETH", "SOL")


def audit(rounds=3):
    stats = defaultdict(list)
    previous = set()
    due = {}
    paused = set()

    def probe(provider, url, spacing, requested, extract):
        if provider in paused:
            return {}
        time.sleep(max(0, due.get(provider, 0) - time.monotonic()))
        begin = time.monotonic()
        due[provider] = begin + spacing
        row = dict(requested=requested, ok=False, prices=0, fresh=0, depth=0)
        stats[provider].append(row)
        try:
            payload = read_json(url)
            row["ms"] = round(1000 * (time.monotonic() - begin))
            result = extract(payload, row, datetime.now(UTC))
            row["ok"] = True
            return result
        except (OSError, HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            if isinstance(exc, (OSError, HTTPException)):
                paused.add(provider)
            row["error"] = type(exc).__name__
            return {}

    def coins(payload, row, now):
        page = launches(payload)
        if not 0 <= (now - parse_time(page["as_of"])).total_seconds() <= 180:
            raise ValueError("stale page")
        return page["launches"]

    def dex(payload, row, now):
        pairs = pair_map(payload, mints)
        row["prices"] = sum(bool(positive(p.get("priceUsd"))) for p in pairs.values())
        row["depth"] = sum(bool(positive((p.get("liquidity") or {}).get("usd"))) for p in pairs.values())
        return pairs

    def gecko(payload, row, now):
        pools = gecko_pools(payload, pairs)
        for key, pool in pools.items():
            price = positive(pool.get("base_token_price_usd"))
            if price:
                row["prices"] += 1
                data = dict(venue=pairs[key]["dexId"], close=str(price))
                supplement(data, pairs[key], pool)
                row["depth"] += bool(positive(data.get("liquidity_usd")))
        return pools

    def jupiter(payload, row, now):
        row["prices"] = sum(bool(positive(payload.get(k, {}).get("usdPrice"))) for k in mints)

    def primary(payload, row, now):
        row["prices"] = int(bool(positive(payload.get("price_usd"))))
        try:
            data = snapshot(page[mint], payload, list(pairs.values()), {}, now)
        except ValueError:
            return
        key = (mint, data["last_trade"])
        if key not in previous:
            previous.add(key)
            row["fresh"] = 1
            supplement(data, pairs.get(mint), pools.get(mint))
            row["depth"] = int(bool(positive(data.get("liquidity_usd"))))

    def book(payload, row, now):
        if "result" in payload:
            payload = next(iter(payload["result"].values()))
            stamps = [payload[s][0][2] for s in ("asks", "bids")]
        else:
            stamps = [datetime.fromisoformat(payload["time"]).timestamp()]
            if payload.get("auction_mode"):
                return
        bid, ask = (payload[s][0] for s in ("bids", "asks"))
        if not 0 < Decimal(bid[0]) < Decimal(ask[0]):
            return
        row["prices"] = 1
        row["fresh"] = int(all(0 <= now.timestamp() - t <= 15 for t in stamps))
        row["depth"] = int(bool(positive(bid[1]) and positive(ask[1])))

    page = probe("discovery", PUMP + "/events/since.json?kinds=create", 2, 1, coins)
    mints = sorted(page, key=lambda m: -Decimal(page[m].get("market_cap_usd_at_scan") or 0))[:6]
    start = time.monotonic()
    for i in range(rounds):
        time.sleep(max(0, start + i * 60 - time.monotonic()))
        if mints:
            joined = ",".join(mints)
            pairs = probe("dex", BATCH + joined, 2, len(mints), dex) or {}
            pools = {}
            if pairs:
                addresses = ",".join(p["pairAddress"] for p in pairs.values())
                pools = probe("gecko", GECKO + "multi/" + addresses, 7, len(pairs), gecko) or {}
            probe("jupiter", "https://api.jup.ag/price/v3?ids=" + joined, 2, len(mints), jupiter)
            for mint in mints:
                probe("pump", f"{PUMP}/now/{mint}.json", 2, 1, primary)
        for symbol in SYMBOLS:
            probe("coinbase", BASE + symbol + "-USD/book?level=1", .4, 1, book)
            pair = "XBT" if symbol == "BTC" else symbol
            probe("kraken", "https://api.kraken.com/0/public/Depth?pair=" + pair + "USD&count=1", 1.1, 1, book)

    result = dict(utc=datetime.now(UTC).isoformat(), launches=len(page), watched=len(mints))
    for name, records in stats.items():
        times = sorted(row["ms"] for row in records if row["ok"])
        result[name] = dict(requests=len(records), responses=len(times),
            median_ms=statistics.median(times) if times else None,
            p95_ms=times[math.ceil(.95 * len(times)) - 1] if times else None,
            **{k: sum(r[k] for r in records) for k in ("requested", "prices", "fresh", "depth")})
    return result


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
