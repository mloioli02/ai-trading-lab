"""Opt-in, keyless HTTPS reads. Never contact a URL supplied by a feed."""

import argparse
import csv
import io
import json
import ssl
import time
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from .history import EXTRA, METRICS, TIMES, amount, observations, parse_time, validate_mint

PUMP = "https://pumpdata.fun"
DEX = "https://api.dexscreener.com/token-pairs/v1/solana"
COLUMNS = ("timestamp", "close", "mint", "liquidity_usd", *TIMES, *METRICS, *EXTRA)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_json(url: str):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "ai-trading-lab/2"})
    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"] and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    opener = build_opener(NoRedirect, HTTPSHandler(context=context))
    with opener.open(request, timeout=12) as response:
        payload = response.read(4_000_001)
        if len(payload) > 4_000_000:
            raise ValueError("market-data response too large")
        return json.loads(payload, parse_float=Decimal)


def metric(value, *, share=False):
    """Drop invalid or withheld fields instead of imputing or clipping them."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
        if not number.is_finite() or abs(number.as_tuple().exponent) > 24:
            return None
        return str(amount(format(number, "f"), share=share))
    except (InvalidOperation, ValueError):
        return None


def launches(page: dict) -> dict:
    as_of = parse_time(page["as_of"])
    records = {}
    for event in page["events"]:
        if event["kind"] != "create":
            continue
        mint = validate_mint(event["mint"])
        launched = parse_time(event["at"])
        if launched > as_of or launched.timestamp() != event["ts"]:
            raise ValueError("inconsistent launch timestamp")
        record = {
            "mint": mint,
            "launched_at": launched.isoformat(),
            "launch_as_of": as_of.isoformat(),
            "deployer": event.get("deployer"),
            "dev_bought_share": metric(event.get("dev_bought_share"), share=True),
            "dev_sold_share_of_bought": metric(event.get("dev_sold_share_of_bought"), share=True),
            "dev_sold_sol": metric(event.get("dev_sold_sol")),
            "early_buy_share": metric(event.get("early_buy_share"), share=True),
        }
        if (as_of - launched).total_seconds() < 10:
            record["early_buy_share"] = None
        if event.get("supply_source") in ("chain", "launch"):
            record["market_cap_usd_at_scan"] = metric(event.get("market_cap_usd_now"))
        records[mint] = record
    return {"as_of": page["as_of"], "next_since": page["next_since"],
            "more": page["more"], "launches": records}


def pool_for(pairs: list, mint: str, venue: str, price: Decimal) -> dict:
    # Keep price and pool on the same venue. Never add unrelated pools together.
    dex = {"curve": "pumpfun", "pumpswap": "pumpswap"}.get(venue)
    if not dex:
        return {}
    matches = [pair for pair in pairs if pair.get("chainId") == "solana"
               and pair.get("dexId") == dex and pair.get("baseToken", {}).get("address") == mint
               and pair.get("quoteToken", {}).get("address") == "So11111111111111111111111111111111111111112"]
    if len(matches) != 1:
        return {}
    pair = matches[0]
    quote = metric(pair.get("priceUsd"))
    if not quote or abs(Decimal(quote) - price) > price * Decimal("0.10"):
        return {}
    return {"liquidity_usd": metric((pair.get("liquidity") or {}).get("usd")),
            "pair_address": pair.get("pairAddress")}


def concentration(screen: dict, mint: str, received: datetime) -> dict:
    if not screen.get("as_of"):
        return {}
    observed = parse_time(screen["as_of"])
    if not 0 <= (received - observed).total_seconds() <= 120:
        return {}
    for item in screen.get("pass", []) + screen.get("near", []):
        if item.get("mint") == mint:
            share = metric(item.get("top10_share"), share=True)
            if share is not None:
                return {"top10_share": share, "holders_as_of": observed.isoformat()}
    return {}


def snapshot(launch: dict, now: dict, pairs: list, screen: dict, received: datetime) -> dict:
    mint = validate_mint(launch["mint"])
    if now["mint"] != mint or now.get("price_source") != "live":
        raise ValueError("missing live price or wrong mint")
    price = metric(now.get("price_usd"))
    if not price or Decimal(price) <= 0 or not now.get("last_trade"):
        raise ValueError("missing positive USD price or trade time")
    last, as_of = parse_time(now["last_trade"]), parse_time(now["as_of"])
    launched = parse_time(launch["launched_at"])
    if not launched <= last <= as_of <= received or (received - last).total_seconds() > 120:
        raise ValueError("stale or inconsistent price timestamps")
    if not launched <= parse_time(launch["launch_as_of"]) <= received:
        raise ValueError("inconsistent launch snapshot time")
    row = {key: launch.get(key) for key in (
        "mint", "launched_at", "launch_as_of", "deployer", "dev_bought_share",
        "dev_sold_share_of_bought", "dev_sold_sol", "early_buy_share",
    )}
    row.update(timestamp=received.isoformat(), close=price, venue=now.get("venue"),
               source="pumpdata.fun", last_trade=last.isoformat(), price_as_of=as_of.isoformat())
    if now.get("supply_source") in ("chain", "launch"):
        row.update(supply_source=now["supply_source"], market_cap_usd=metric(now.get("market_cap_usd")))
    row.update(pool_for(pairs, mint, now.get("venue"), Decimal(price)))
    holders = concentration(screen, mint, received)
    if holders and parse_time(holders["holders_as_of"]) >= launched:
        row.update(holders)
    return row


def capture(launch: dict, output: Path) -> None:
    mint = validate_mint(launch["mint"])
    now = read_json(f"{PUMP}/now/{mint}.json")
    pairs = read_json(f"{DEX}/{mint}")
    try:
        screen = read_json(f"{PUMP}/screener.json")
    except HTTPError as exc:
        if exc.code not in (401, 403, 404):
            raise
        screen = {}  # A free cached screener isn't always available.
    row = snapshot(launch, now, pairs, screen, datetime.now(UTC))
    # Validate before opening the output. A failed request never writes a partial bar.
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS)
    writer.writeheader()
    writer.writerow(row)
    incoming = next(observations(buf.getvalue().splitlines()))
    output.parent.mkdir(parents=True, exist_ok=True)
    new = not output.exists()
    if not new:
        with output.open(encoding="utf-8", newline="") as stream:
            if next(csv.reader(stream), []) != list(COLUMNS):
                raise ValueError("refusing to append to a different CSV schema")
            stream.seek(0)
            for prior in observations(stream):
                if prior.mint != mint or prior.timestamp >= incoming.timestamp:
                    raise ValueError("wrong mint or out-of-order capture")
            if parse_time(prior.features["last_trade"]) >= parse_time(incoming.features["last_trade"]):
                raise ValueError("no new trade timestamp, skipping duplicate snapshot")
        with output.open("rb") as existing:
            existing.seek(-1, 2)
            if existing.read(1) not in (b"\r", b"\n"):
                raise ValueError("refusing to append after an unterminated record")
    with output.open("x" if new else "a", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        if new:
            writer.writeheader()
        writer.writerow(row)
    print(f"Captured {mint} at {row['timestamp']} in {output}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m trading_lab.pump")
    sub = parser.add_subparsers(dest="command", required=True)
    discover = sub.add_parser("discover", help="save one page of recent Pump.fun launches")
    discover.add_argument("output", type=Path)
    discover.add_argument("--since", type=int, help="previous next_since cursor")
    sample = sub.add_parser("sample", help="append fresh point-in-time observations of one mint")
    sample.add_argument("launches", type=Path)
    sample.add_argument("mint", type=validate_mint)
    sample.add_argument("output", type=Path)
    sample.add_argument("--samples", type=int, default=1)
    sample.add_argument("--interval", type=int, default=60, help="seconds between samples, minimum 60")
    args = parser.parse_args()
    try:
        if args.command == "discover":
            url = f"{PUMP}/events/since.json?kinds=create"
            if args.since is not None:
                url += f"&since={args.since}"
            page = launches(read_json(url))
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as stream:
                json.dump(page, stream, indent=2)
            print(f"{len(page['launches'])} launches, more={page['more']}, next_since={page['next_since']}")
            for mint in list(page["launches"])[-5:]:
                print(mint, page["launches"][mint]["launched_at"])
        else:
            if not 1 <= args.samples <= 60 or args.interval < 60:
                raise ValueError("choose 1–60 samples at least 60 seconds apart")
            launch = json.loads(args.launches.read_text(encoding="utf-8"))["launches"][args.mint]
            if launch["mint"] != args.mint:
                raise ValueError("launch record does not match requested mint")
            for index in range(args.samples):
                if index:
                    time.sleep(args.interval)
                capture(launch, args.output)
    except (OSError, URLError, ValueError, KeyError, TypeError, AttributeError, csv.Error) as exc:
        parser.error(f"capture stopped ({exc}). No paid fallback or automatic retry.")


if __name__ == "__main__":
    main()
