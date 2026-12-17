"""Binance spot archive. Check source bytes, retain originals, never repair a gap."""
import calendar
import csv
import hashlib
import io
import json
import os
import ssl
import time
import zipfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path("runs/phase6")
ASSETS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
START = 1640995200
END = 1767225600
BASE = "https://data.binance.vision/data/spot/monthly/klines/"
HEADER = "venue,symbol,utc_seconds,open,high,low,close,volume,quote_volume,trades,taker_base,taker_quote"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def immutable(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"immutable file changed: {path}")
        return
    tmp = path.with_suffix(path.suffix + ".partial-" + str(os.getpid()))
    with tmp.open("xb") as f:
        f.write(data)
    tmp.chmod(0o444)
    os.link(tmp, path)
    tmp.unlink()


def get(path, url):
    if path.exists():
        return path.read_bytes()
    context = ssl.create_default_context()
    if not context.cert_store_stats()['x509_ca'] and Path('/etc/ssl/cert.pem').is_file():
        context.load_verify_locations(cafile='/etc/ssl/cert.pem')
    for attempt in range(3):
        try:
            time.sleep(.12)
            with urlopen(url, timeout=25, context=context) as response:
                data = response.read(4000001)
            if len(data) > 4000000:
                raise ValueError("oversize archive")
            return data
        except HTTPError as exc:
            if exc.code < 500 or attempt == 2:
                raise
        except OSError:
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def normalize(raw, year):
    divisor = 1000000 if raw >= 10**15 else 1000
    if divisor != (1000000 if year >= 2025 else 1000) or raw % (divisor * 3600):
        raise ValueError("unexpected unit or hourly boundary")
    return raw // divisor, divisor


def monthly(symbol, year, month, root):
    slug = f"{symbol}-1h-{year}-{month:02d}"
    path = root/"raw"/(slug + ".zip")
    check = Path(str(path) + ".CHECKSUM")
    url = f"{BASE}{symbol}/1h/{path.name}"
    checksum = get(check, url + ".CHECKSUM")
    raw = get(path, url)
    if sha(raw) != checksum.decode().split()[0]:
        raise ValueError("archive hash mismatch: " + slug)
    immutable(path, raw)
    immutable(check, checksum)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.namelist() != [slug + ".csv"] or z.infolist()[0].file_size > 4000000:
            raise ValueError("archive member mismatch")
        records = list(csv.reader(io.StringIO(z.read(slug + ".csv").decode("ascii"))))
    expected = int(datetime(year, month, 1, tzinfo=UTC).timestamp())
    end = expected + 86400 * calendar.monthrange(year, month)[1]
    rows, incomplete = [], []
    for row in records:
        if len(row) != 12:
            raise ValueError("bad column count")
        stamp, divisor = normalize(int(row[0]), year)
        if (expected <= stamp < end and int(row[8]) == 0 and int(row[6]) != (stamp+3600)*divisor-1):
            incomplete.append(stamp)
            continue
        if not expected <= stamp < end or int(row[6]) != (stamp+3600)*divisor-1:
            raise ValueError("invalid timestamp range")
        o,h,l,c,v,q,tb,tq = map(Decimal, row[1:6]+[row[7],row[9],row[10]])
        if not (0 < l <= min(o,c) <= max(o,c) <= h and 0 <= tb <= v and 0 <= tq <= q
                and int(row[8]) >= 0 and all(x.is_finite() for x in (o,h,l,c,v,q,tb,tq))):
            raise ValueError("invalid bar")
        rows.append([symbol,stamp]+row[1:6]+row[7:11])
    return rows, dict(url=url, incomplete=incomplete, sha256=sha(raw), rows=len(rows), unit="us" if year >= 2025 else "ms")


def quality(stamps):
    if stamps != sorted(set(stamps)):
        raise ValueError("duplicate or reversed hours")
    return sorted(set(range(START,END,3600)).difference(stamps))


def collect(root=ROOT):
    result = {}
    for symbol in ASSETS:
        pages, rows = [], []
        for year in range(2022,2026):
            for month in range(1,13):
                chunk, source = monthly(symbol, year, month, root)
                rows.extend(chunk)
                pages.append(source)
            print(symbol, year, len(rows), flush=True)
        gaps = quality([r[1] for r in rows])
        data = (HEADER + "\n" + "".join("binance," + ",".join(map(str,r)) + "\n" for r in rows)).encode()
        immutable(root/(symbol+".csv"), data)
        result[symbol] = dict(rows=len(rows), missing=gaps, zero_volume=sum(Decimal(r[7])==0 for r in rows),
                              sha256=sha(data), archives=pages)
    immutable(root/"quality.json", (json.dumps(result, sort_keys=True, indent=2)+"\n").encode())
    return result


if __name__ == "__main__":
    collect()
