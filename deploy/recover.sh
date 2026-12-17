#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 && $# == 1 ]] || exit 1
python3 deploy/snapshot.py --verify "$1"
read -rp "Type RESTORE to replace all three states and retain a rollback copy: " approval
[[ $approval == RESTORE ]] || exit 1
systemctl stop lab-snapshot.timer
trap 'systemctl start lab-snapshot.timer' EXIT
systemctl is-active --quiet lab-snapshot.service && { echo "Backup running, wait and retry"; exit 1; }
docker compose stop
python3 deploy/snapshot.py --restore "$1"
docker compose up -d --wait --wait-timeout 180
