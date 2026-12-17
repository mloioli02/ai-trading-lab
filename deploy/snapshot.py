"""Consistent three-service snapshots. Only restore with writers stopped."""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from pathlib import Path

DATABASES = {"state/live.sqlite3": ("portfolios", "ticks", "journal"),
             "liquid-state/paper.sqlite3": ("books", "accounts", "log"),
             "desk-state/registry.sqlite3": ("studies", "decisions", "briefs")}


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate(folder):
    hashes = json.loads((folder / "hashes.json").read_text())
    if not set(DATABASES).issubset(hashes):
        raise ValueError("incomplete snapshot")
    for name, expected in hashes.items():
        file = folder / name
        if (name not in DATABASES and not name.startswith(("desk-state/history/", "desk-state/briefs/")) or
                ".." in Path(name).parts or file.is_symlink() or not file.resolve().is_relative_to(folder.resolve())
                or checksum(file) != expected):
            raise ValueError("unsafe or corrupt snapshot")
    for name, tables in DATABASES.items():
        with closing(sqlite3.connect((folder/name).resolve().as_uri()+"?immutable=1&mode=ro", uri=True)) as db:
            if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("database check failed")
            for table in tables:
                db.execute("SELECT 1 FROM " + table + " LIMIT 1")
            if "portfolios" in tables and set(db.execute("SELECT name FROM portfolios")) != {
                    ("baseline",), ("memory",), ("conservative",)}:
                raise ValueError("missing benchmark portfolio")
    return hashes


def create(root):
    vault = root/"snapshots"
    vault.mkdir(mode=0o700, exist_ok=True)
    target = vault / datetime.now(UTC).strftime("set-%Y%m%dT%H%M%S%fZ")
    with tempfile.TemporaryDirectory(dir=vault) as tmp:
        folder = Path(tmp)
        with ExitStack() as locks:
            for name in DATABASES:
                uri = (root/name).resolve().as_uri()
                db = locks.enter_context(closing(sqlite3.connect(uri+"?mode=rw", uri=True, timeout=20)))
                db.execute("BEGIN IMMEDIATE")
            for name in DATABASES:
                (folder/name).parent.mkdir(parents=True, exist_ok=True)
                uri = (root/name).resolve().as_uri()
                with closing(sqlite3.connect(uri+"?mode=ro", uri=True)) as src, closing(
                        sqlite3.connect(folder/name)) as dest:
                    src.backup(dest)
                    dest.execute("PRAGMA journal_mode=DELETE")
        for sub in ("desk-state/history", "desk-state/briefs"):
            for file in (root/sub).rglob("*"):
                if file.is_file() and not file.is_symlink() and file.suffix in (".json", ".txt"):
                    path = folder / file.relative_to(root)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(file, path)
        hashes = {str(p.relative_to(folder)): checksum(p) for p in folder.rglob("*") if p.is_file()}
        (folder/"hashes.json").write_text(json.dumps(hashes, sort_keys=True))
        validate(folder)
        folder.rename(target)
    for old in sorted(vault.glob("set-????????T????????????Z"))[:-3]:
        shutil.rmtree(old)
    return target


def restore(root, snapshot, owner=None):
    hashes = validate(snapshot)
    archive = Path(tempfile.mkdtemp(prefix="rollback-", dir=root/"snapshots"))
    planned = list(hashes)
    for name in DATABASES:
        planned.extend(name + ext for ext in ("-wal", "-shm", "-journal"))
    moved, installed = [], []
    try:
        for name in planned:
            live = root/name
            if live.exists():
                (archive/name).parent.mkdir(parents=True, exist_ok=True)
                live.rename(archive/name)
                moved.append(name)
        for name in hashes:
            live = root/name
            live.parent.mkdir(parents=True, exist_ok=True)
            installed.append(live)
            shutil.copyfile(snapshot/name, live)
            if owner:
                os.chown(live, *owner)
                os.chown(live.parent, *owner)
            if checksum(live) != hashes[name]:
                raise ValueError("copy mismatch")
    except BaseException:
        for file in installed:
            file.unlink(missing_ok=True)
        for name in moved:
            (archive/name).rename(root/name)
        raise
    return archive


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--restore", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        validate(args.verify)
    elif args.restore:
        print(restore(Path.cwd(), args.restore, (10001, 10001)))
    else:
        print(create(Path.cwd()))
