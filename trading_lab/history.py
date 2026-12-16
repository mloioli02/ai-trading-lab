"""Strict CSV ingestion. Preserve observation order and never fill gaps."""

import csv
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Iterable, Iterator


@dataclass(frozen=True)
class Observation:
    timestamp: datetime
    close: Decimal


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
            yield Observation(timestamp, Decimal(price))
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    if previous is None:
        raise ValueError("CSV contains no observations")
