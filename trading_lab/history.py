"""Strict CSV ingestion. Preserve observation order and never fill gaps."""

import csv
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Iterable, Iterator


@dataclass(frozen=True)
class Observation:
    timestamp: datetime
    close: Decimal
    mint: str | None = None
    liquidity_usd: Decimal | None = None
    liquidity_column: bool = False
    fill_allowed: bool = True
    features: dict[str, str] = field(default_factory=dict)
    enriched: bool = False


SHARES = ("top10_share", "dev_bought_share", "dev_sold_share_of_bought",
          "early_buy_share", "bundled_supply_share")
TIMES = ("launched_at", "launch_as_of", "holders_as_of", "last_trade", "price_as_of")
METRICS = ("market_cap_usd", "dev_sold_sol", *SHARES)
EXTRA = ("deployer", "venue", "source", "pair_address", "supply_source")


TOKEN_COLUMNS = ("mint", "fill_allowed", "liquidity_usd", *TIMES, *METRICS, *EXTRA)


def validate_mint(value: str) -> str:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    number = 0
    if 32 <= len(value) <= 44 and all(c in alphabet for c in value):
        for c in value:
            number = number * 58 + alphabet.index(c)
        if len(value) - len(value.lstrip("1")) + (number.bit_length() + 7) // 8 == 32:
            return value
    raise ValueError("expected a case-sensitive Solana mint address")


def amount(value: str, *, share: bool = False) -> Decimal:
    if not re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,24})?", value):
        raise ValueError("expected nonnegative plain decimal data")
    number = Decimal(value)
    if share and number > 1:
        raise ValueError("supply shares must be fractions in [0, 1]")
    return number


def enrich(row: dict[str, str], timestamp: datetime, price: Decimal) -> Observation:
    mint = validate_mint(row["mint"]) if "mint" in row else None
    liquid = amount(row["liquidity_usd"]) if row.get("liquidity_usd") else None
    allowed = row.get("fill_allowed", "1")
    if allowed not in ("0", "1"):
        raise ValueError("fill_allowed must be 0 or 1")
    features = {k: row[k] for k in EXTRA if row.get(k)}
    for key in METRICS:
        if row.get(key):
            features[key] = str(amount(row[key], share=key in SHARES))
    for key in TIMES:
        if row.get(key):
            observed = parse_time(row[key])
            if observed > timestamp:
                raise ValueError(f"{key} is in the future")
            features[key] = observed.isoformat()
    if "launched_at" in features:
        launch = parse_time(features["launched_at"])
        if any(parse_time(features[k]) < launch for k in TIMES if k in features):
            raise ValueError("token data predates launch")
        features["age_seconds"] = str(int((timestamp - launch).total_seconds()))
    return Observation(timestamp, price, mint, liquid, "liquidity_usd" in row,
                       allowed == "1", features,
                       any(key in row for key in TOKEN_COLUMNS))


def parse_time(value: str) -> datetime:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return datetime.fromisoformat(value).replace(tzinfo=UTC)
    if not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-5][0-9]"
        r"(?::[0-5][0-9](?:\.[0-9]{1,6})?)?(?:Z|[+-][0-9]{2}:[0-5][0-9])",
        value,
    ):
        raise ValueError("expected YYYY-MM-DD or an ISO timestamp with timezone")
    return datetime.fromisoformat(value).astimezone(UTC)


def observations(lines: Iterable[str]) -> Iterator[Observation]:
    reader = csv.reader(lines, strict=True)
    header = [column.strip().lower() for column in next(reader, [])]
    if not {"timestamp", "close"} <= set(header) or len(set(header)) != len(header):
        raise ValueError("CSV needs unique column names including timestamp and close")
    time_column, price_column = header.index("timestamp"), header.index("close")
    previous = None
    for row in reader:
        try:
            if len(row) != len(header):
                raise ValueError("wrong number of fields")
            timestamp = parse_time(row[time_column].strip())
            if previous is not None and timestamp <= previous:
                raise ValueError("timestamps must strictly increase")
            price = row[price_column].strip()
            if not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,18})?", price) or Decimal(price) <= 0:
                raise ValueError("close must be positive decimal text (16 whole, 18 fractional digits max)")
            previous = timestamp
            data = dict(zip(header, (v.strip() for v in row)))
            yield enrich(data, timestamp, Decimal(price))
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    if previous is None:
        raise ValueError("CSV contains no observations")
