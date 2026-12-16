"""Container guardrails, progress monitoring and consistent SQLite backups."""
import os
import signal
import sqlite3
import sys
import threading
import time
from contextlib import closing
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path

from .portfolio import get, put

DATA = Path("/data")
DB = DATA / "live.sqlite3"


def backup(db, folder, now):
    day = datetime.fromtimestamp(now, UTC).date().isoformat()
    target = folder / f"live-{day}.sqlite3"
    if target.exists() and get(db, "backup_day") == day:
        return
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = folder / "current.tmp"
    with closing(sqlite3.connect(tmp)) as dst:
        db.backup(dst, pages=256)
        if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("backup integrity check failed")
        dst.execute("PRAGMA journal_mode=DELETE")
    tmp.replace(target)
    for old in sorted(folder.glob("live-????-??-??.sqlite3"))[:-3]:
        old.unlink()
    with db:
        put(db, "last_backup", now)
        put(db, "backup_day", day)
        put(db, "backup_error", None)


def maintain(db):
    try:
        backup(db, DATA / "backups", time.time())
    except (OSError, sqlite3.Error) as exc:
        with db:
            put(db, "backup_error", str(exc))
        print("SQLite backup failed", file=sys.stderr, flush=True)


def healthy(path, port, now):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        if not get(db, "running") or not get(db, "protected"):
            return False
        last = max(get(db, "heartbeat", 0), get(db, "started", 0))
        if now - last > max(240, 3 * get(db, "interval", 60)):
            return False
    with closing(HTTPConnection("127.0.0.1", port, timeout=4)) as http:
        http.request("GET", "/api/status")
        return http.getresponse().status == 401


def watchdog():
    misses = 0
    while True:
        time.sleep(60)
        try:
            okay = healthy(DB, 8765, time.time())
        except Exception:
            okay = False
        misses = 0 if okay else misses + 1
        if misses >= 3:
            print("Local runner or access check stalled. Restarting.", file=sys.stderr, flush=True)
            os._exit(1)  # A stalled main thread cannot cooperate. SQLite recovers its WAL.


def stop(*_):
    raise SystemExit(0)


def main():
    import fcntl
    from .live import run
    from .portfolio import Rules
    os.umask(0o077)
    os.environ["LAB_CLOUD"] = "1"
    os.environ["LAB_PASSWORD_FILE"] = "/run/secrets/dashboard"
    with (DATA / "runner.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        signal.signal(signal.SIGTERM, stop)
        threading.Thread(target=watchdog, daemon=True).start()
        run(DB, Rules(), 60, 6, 0, 8765)


if __name__ == "__main__":
    if sys.argv[1:] == ["health"]:
        sys.exit(0 if healthy(DB, 8765, time.time()) else 1)
    main()
