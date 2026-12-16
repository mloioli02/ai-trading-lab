"""Batch, read-only market feeds. No swaps, credentials or provider-supplied URLs."""
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from http.client import HTTPException

from .history import parse_time, validate_mint
from .pump import metric

BATCH = "https://api.dexscreener.com/tokens/v1/solana/"
GECKO = "https://api.geckoterminal.com/api/v2/networks/solana/pools/"
SOL = "So11111111111111111111111111111111111111112"


def pair_map(pairs, mints):
    """Only unambiguous Pump.fun or PumpSwap pools against wrapped SOL."""
    choices = {}
    for pair in pairs:
        mint = pair.get("baseToken", {}).get("address")
        if (mint not in mints or pair.get("chainId") != "solana"
                or pair.get("dexId") not in ("pumpfun", "pumpswap")
                or pair.get("quoteToken", {}).get("address") != SOL):
            continue
        validate_mint(pair["pairAddress"])
        choices.setdefault(mint, []).append(pair)
    return {key: rows[0] for key, rows in choices.items() if len(rows) == 1}


def gecko_pools(payload, pairs):
    result = {}
    for item in payload["data"]:
        links = item["relationships"]
        mint = links["base_token"]["data"]["id"].removeprefix("solana_")
        pair = pairs.get(mint)
        if not pair:
            continue
        address = pair["pairAddress"]
        attributes = item["attributes"]
        dex = links["dex"]["data"]["id"]
        if (item["id"] != "solana_" + address or attributes["address"] != address
                or links["base_token"]["data"]["id"] != "solana_" + mint
                or links["quote_token"]["data"]["id"] != "solana_" + SOL
                or (pair["dexId"], dex) not in (("pumpfun", "pump-fun"), ("pumpswap", "pumpswap"))):
            continue
        result[mint] = attributes
    return result


def positive(value):
    try:
        number = Decimal(str(value))
        if number.is_finite() and 0 < number < Decimal("1e16") and number.adjusted() >= -24:
            return number
    except InvalidOperation:
        pass
    return None


def supplement(data, pair, pool):
    """Only attribute alternate depth to the exact pool at a compatible price."""
    if not pool or not pair or data.get("liquidity_usd") is not None:
        return
    if data.get("venue") != "pumpswap" or pair["dexId"] != "pumpswap":
        return  # Curve reserve estimates can include virtual balances.
    price, reserve = positive(pool.get("base_token_price_usd")), metric(pool.get("reserve_in_usd"))
    close = Decimal(data["close"])
    if price and reserve and abs(price - close) <= close * Decimal("0.10"):
        data.update(liquidity_usd=reserve, pair_address=pair["pairAddress"],
                    depth_source="geckoterminal")


def last_swap(payload, mint, pair, received):
    """Use an actual timestamped swap, never pool creation or HTTP receipt as trade time."""
    trades = []
    for event in payload["data"]:
        trade = event["attributes"]
        if trade.get("is_anomalous") is not False:
            continue
        assets = (trade.get("from_token_address"), trade.get("to_token_address"))
        if assets not in ((mint, SOL), (SOL, mint)):
            continue
        stamp = parse_time(trade["block_timestamp"])
        if not 0 <= (received - stamp).total_seconds() <= 120:
            continue
        price = positive(trade.get("price_from_in_usd" if assets[0] == mint else "price_to_in_usd"))
        if price:
            trades.append((stamp, price))
    if not trades:
        raise ValueError("no fresh matching pool trade")
    stamp, price = max(trades, key=lambda x: x[0])
    return {"mint": mint, "price_source": "live", "price_usd": format(price, ".24f"),
            "last_trade": stamp.isoformat(), "as_of": stamp.isoformat(),
            "venue": "curve" if pair["dexId"] == "pumpfun" else "pumpswap"}


class Batch:
    """Bound alternate traffic to one multi-pool read and two trade reads per cycle."""

    def __init__(self, fetch, selected, warn):
        self.pairs, self.pools = {}, {}
        self.fetch, self.warn = fetch, warn
        self.remaining = 2
        self.scanned = datetime.now(UTC)
        if not selected:
            return
        try:
            addresses = ",".join(validate_mint(m) for m in selected[:30])
            self.pairs = pair_map(fetch(BATCH + addresses), selected)
            if self.pairs:
                ids = ",".join(p["pairAddress"] for p in list(self.pairs.values())[:20])
                self.pools = gecko_pools(fetch(GECKO + "multi/" + ids), self.pairs)
        except (OSError, HTTPException, ValueError, TypeError, AttributeError, KeyError) as exc:
            warn("batch", exc)

    def alternate(self, mint):
        pair = self.pairs.get(mint)
        if not pair or self.remaining <= 0:
            raise ValueError("no additional timestamped quote available")
        self.remaining -= 1
        payload = self.fetch(GECKO + pair["pairAddress"] + "/trades")
        return last_swap(payload, mint, pair, datetime.now(UTC))
