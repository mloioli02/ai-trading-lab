"""UTC research coordinator. Never imports an execution loop or authorizes releases."""
import argparse
import os
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from pathlib import Path

from .brief import compose
from .datasets import collect
from .registry import event, registry, run_studies


def publish(root, body, name):
    path = root / "briefs"
    path.mkdir(parents=True, exist_ok=True)
    tmp = path / (name + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    tmp.replace(path / name)


def review(db, root, benchmark, liquid, now, download=True, studies=True):
    """On first launch review yesterday. On restart catch up from the last saved day."""
    yesterday = (now - timedelta(minutes=5)).date() - timedelta(days=1)
    last = db.execute("SELECT max(day) FROM briefs").fetchone()[0]
    start = datetime.fromisoformat(last).date() + timedelta(days=1) if last else yesterday
    if download:
        try:
            collect(root / "history")
        except (ValueError, OSError, HTTPException, TypeError, KeyError, IndexError) as exc:
            event(db, "collection incomplete", exc)
    if studies:
        run_studies(db, root / "history")
    while start <= yesterday:
        body = compose(db, benchmark, liquid, start)
        with db:
            db.execute("INSERT INTO briefs VALUES (?,?)", (str(start), body))
        publish(root, body, str(start) + ".txt")
        start += timedelta(days=1)
    row = db.execute("SELECT body FROM briefs ORDER BY day DESC LIMIT 1").fetchone()
    if row:
        publish(root, row[0], "latest.txt")
    return compose(db, benchmark, liquid, now.date())


def main():
    import fcntl
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("runs/desk"))
    parser.add_argument("--benchmark", type=Path, default=Path("runs/live.sqlite3"))
    parser.add_argument("--liquid", type=Path, default=Path("runs/liquid/paper.sqlite3"))
    parser.add_argument("--daemon", action="store_true", help="review daily at 00:05 UTC with catch-up")
    parser.add_argument("--offline", action="store_true", help="only use existing snapshots")
    parser.add_argument("--reports-only", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    args.root.mkdir(parents=True, exist_ok=True)
    with (args.root / "lead.lock").open("a") as lock, closing(registry(args.root / "registry.sqlite3")) as db:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        last = None
        while True:
            if os.getenv("LAB_PULSE"):
                Path(os.environ["LAB_PULSE"]).touch()
            now = datetime.now(UTC)
            due = (now - timedelta(minutes=5)).date()
            if last is None or last < due:
                current = review(db, args.root, args.benchmark, args.liquid, now, not (args.offline or args.reports_only), not args.reports_only)
                print("Partial day preview\n" + current, flush=True)
                last = due
            if not args.daemon:
                return
            time.sleep(30)


if __name__ == "__main__":
    main()
