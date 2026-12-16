#!/usr/bin/env bash
# Offline restore. Keep the original database and sidecars together for rollback.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 && $# == 1 ]] || { echo 'Usage: sudo bash deploy/restore.sh BACKUP.sqlite3'; exit 1; }
source_db=$(realpath -e "$1")
[[ $source_db != "$PWD/state/live.sqlite3" ]] || { echo 'Choose a backup copy'; exit 1; }
python3 - "$source_db" <<'PY'
import sqlite3, sys
from pathlib import Path
path = Path(sys.argv[1])
db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
    sys.exit("Backup failed integrity check")
if set(db.execute("SELECT name FROM portfolios")) != {("baseline",), ("memory",), ("conservative",)}:
    sys.exit("Expected all three paper portfolios")
PY
echo "Restoring $source_db. Later trades will only be in the archived database."
read -rp "Type RESTORE to proceed: " approval
[[ $approval == RESTORE ]] || exit 1
archive=$(mktemp -d "$PWD/state/recovery.XXXXXXXX")
install -o 10001 -g 10001 -m 0600 "$source_db" "$archive/checked.sqlite3"
docker compose stop lab
echo "Prior state will be kept in $archive"
for file in state/live.sqlite3{,-wal,-shm,-journal}; do
    if [[ -e "$file" ]]; then mv "$file" "$archive/"; fi
done
mv "$archive/checked.sqlite3" state/live.sqlite3
docker compose up -d --wait --wait-timeout 180
