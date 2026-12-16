"""Strict snapshots for private research. No current candle, gap fill or public export."""
import csv
import hashlib
import json
import time
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from math import isfinite

from .probe import BASE, SYMBOLS
from .pump import read_json

START = date(2022, 1, 1)
CUT = date(2025, 1, 1)
END = date(2026, 1, 1)
DAY = timedelta(days=1)
CRYPTO = tuple(s + "-USD" for s in SYMBOLS)


@dataclass(frozen=True)
class Candle:
    day: str
    open: float
    high: float
    low: float
    close: float
    volume: float

    def check(self):
        values = self.open, self.high, self.low, self.close, self.volume
        if not all(isfinite(x) and x > 0 for x in values):
            raise ValueError("nonpositive or nonfinite candle")
        if not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise ValueError("impossible OHLC range")
        if date.fromisoformat(self.day).isoformat() != self.day:
            raise ValueError("noncanonical date")


def validate(rows, sessions):
    if not rows or [x.day for x in rows] != sessions or sorted(set(sessions)) != sessions:
        raise ValueError("missing, duplicate or disordered sessions")
    for x in rows:
        x.check()
    return tuple(rows)


def days(start, end):
    return [(start + DAY * i).isoformat() for i in range((end - start).days)]


def fetch_days(market, start, end, fetch=read_json):
    if market not in CRYPTO or start >= end or end > datetime.now(UTC).date():
        raise ValueError("expected completed UTC days in an approved market")
    rows = []
    since = start
    while since < end:
        until = min(end, since + DAY * 250)
        url = (BASE + market + "/candles?granularity=86400&start=" + since.isoformat()
               + "T00:00:00Z&end=" + until.isoformat() + "T00:00:00Z")
        page = fetch(url)
        chunk = []
        for stamp, low, high, opening, close, volume in page:
            dt = datetime.fromtimestamp(stamp, UTC)
            if type(stamp) is not int or stamp % 86400:
                raise ValueError("invalid daily boundary")
            if since <= dt.date() < until:
                chunk.append(Candle(dt.date().isoformat(), *map(float, (opening, high, low, close, volume))))
        rows.extend(validate(list(reversed(chunk)), days(since, until)))
        since = until
        if since < end:
            time.sleep(.5)
    return validate(rows, days(start, end))


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def store(root, market, kind, rows, source, sessions):
    validate(rows, sessions)
    if market in CRYPTO:
        if kind != "crypto" or sessions != days(START, END):
            raise ValueError("unexpected crypto universe or window")
    elif kind not in ("stock", "etf") or not market.isalpha() or not market.isascii() or not market.isupper():
        raise ValueError("unknown market")
    if not source.startswith("https://"):
        raise ValueError("source URL required")
    base = root / market
    base.mkdir(parents=True, exist_ok=True)
    if (base / "manifest.json").exists():
        raise FileExistsError("refusing to replace a sealed dataset")
    manifest = dict(symbol=market, kind=kind, source=source, retrieved=datetime.now(UTC).isoformat(),
                    start=str(START), cut=str(CUT), end=str(END), sessions=sessions)
    for name, subset in [("development", [x for x in rows if x.day < str(CUT)]),
                         ("validation", [x for x in rows if x.day >= str(CUT)])]:
        payload = [asdict(x) for x in subset]
        manifest[name] = dict(count=len(payload), sha256=digest(payload))
        (base / (name + ".json")).write_text(canonical(payload))
    (base / "manifest.json").write_text(canonical(manifest))
    return manifest


def load(base, manifest, partition):
    data = json.loads((base / (partition + ".json")).read_text())
    if manifest[partition] != dict(count=len(data), sha256=digest(data)):
        raise ValueError("snapshot digest mismatch")
    sessions = [x for x in manifest["sessions"] if (x < str(CUT)) == (partition == "development")]
    return validate([Candle(**row) for row in data], sessions)


def collect(root):
    for market in CRYPTO:
        if (root / market / "manifest.json").is_file():
            continue
        rows = fetch_days(market, START, END)
        print(market, len(rows), "completed UTC days", flush=True)
        store(root, market, "crypto", rows, BASE + market + "/candles", days(START, END))
        time.sleep(1)


def import_security(root, market, kind, bars, calendar, source):
    """Trusted split/dividend-adjusted OHLCV and independent exchange session list."""
    sessions = calendar.read_text().splitlines()
    if not sessions or any(not str(START) <= day < str(END) or date.fromisoformat(day).weekday() > 4
                           for day in sessions):
        raise ValueError("invalid US sessions")
    with bars.open(newline="") as f:
        reader = csv.reader(f)
        if next(reader) != ["date", "open", "high", "low", "close", "volume"]:
            raise ValueError("expected adjusted OHLCV")
        rows = [Candle(day, *map(float, values)) for day, *values in reader]
    return store(root, market, kind, rows, source, sessions)


def main():
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description="Import private adjusted US security development data")
    parser.add_argument("kind", choices=("stock", "etf"))
    parser.add_argument("symbol")
    parser.add_argument("bars", type=Path)
    parser.add_argument("calendar", type=Path)
    parser.add_argument("source", help="HTTPS provenance URL without credentials")
    parser.add_argument("--root", type=Path, default=Path("runs/desk/history"))
    args = parser.parse_args()
    import_security(args.root, args.symbol, args.kind, args.bars, args.calendar, args.source)


if __name__ == "__main__":
    main()
