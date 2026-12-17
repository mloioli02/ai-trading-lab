#!/usr/bin/env bash
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ! -e state && ! -e .secrets && ! -e controls ]] || exit 1
export LAB_DASHBOARD_HOST=lab.private-example.ts.net
mkdir .secrets controls
sudo install -d -m 0700 -o 10001 -g 10001 state desk-state desk-state/briefs liquid-state
trap 'docker compose ps; docker compose down' EXIT
python3 -m unittest discover -q
python3 - <<'PY'
from trading_lab.access import create
from pathlib import Path
from secrets import token_urlsafe
p = token_urlsafe(30)
create(Path(".secrets/dashboard"),p)
Path(".secrets/test").write_text(p)
PY
sudo chown 10001:10001 .secrets/dashboard
docker compose config --quiet
docker compose build
docker compose run --rm --no-deps -T -e LAB_CONTROLS=/tmp -v "$PWD/tests:/app/tests:ro" -v "$PWD/deploy:/app/deploy:ro" lab python -m unittest discover -q
# Include the host-network dashboard. Runner and unrelated traffic count too.
nic=$(ip route show default | awk 'NR==1 {print $5}')
stats="/sys/class/net/$nic/statistics"
rx=$(cat "$stats/rx_bytes")
tx=$(cat "$stats/tx_bytes")
start=$(date +%s)
docker compose up -d --wait --wait-timeout 180
for n in 1 2 3; do
    sleep 8
    docker stats --no-stream $(docker compose ps -q)
done
docker stats --no-stream $(docker compose ps -q)
echo "NIC delta seconds=$(( $(date +%s) - start )) received=$(( $(cat "$stats/rx_bytes") - rx )) sent=$(( $(cat "$stats/tx_bytes") - tx ))"
docker image inspect "$(docker compose images -q lab)" --format 'Lab image bytes={{.Size}}'
sudo du -sk state liquid-state desk-state
docker system df
[[ $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/api/status) == 401 ]]
curl -fsS --user "lab:$(cat .secrets/test)" http://127.0.0.1:8765/api/status | python3 -c 'import json,sys; assert len(json.load(sys.stdin)["accounts"])==3'
ss -ltn | grep '127.0.0.1:8765'
setdir=$(sudo python3 deploy/snapshot.py)
for service in lab liquid desk; do
    id=$(docker compose ps -q "$service")
    sudo kill -KILL "$(docker inspect -f '{{.State.Pid}}' "$id")"
    sleep 5
    docker inspect -f "Restart $service {{.RestartCount}}" "$id"
    [[ $(docker inspect -f '{{.RestartCount}}' "$id") -ge 1 ]]
done
docker compose up -d --wait --wait-timeout 180
sudo python3 deploy/snapshot.py
docker compose stop
sudo python3 deploy/snapshot.py --restore "$setdir"
docker compose up -d --wait --wait-timeout 180
docker compose exec -T lab python -m trading_lab.cloud health
sudo python3 deploy/snapshot.py
docker stats --no-stream $(docker compose ps -q)
