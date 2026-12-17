#!/usr/bin/env bash
# For a dedicated, fresh Ubuntu 24.04 LTS server.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]] || { echo 'Run with sudo bash deploy/setup.sh'; exit 1; }
source /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]] || { echo 'Requires Ubuntu 24.04 LTS'; exit 1; }
[[ -t 0 ]] || { echo 'Open an interactive server console first.'; exit 1; }

set_password() {
    install -d -m 0700 .secrets
    python3 -m trading_lab.access .secrets/dashboard
    chown 10001:10001 .secrets/dashboard
    chmod 0400 .secrets/dashboard
}

if [[ ${1:-} == password ]]; then
    set_password
    docker compose up -d --force-recreate --wait --wait-timeout 180
    exit
fi

export DEBIAN_FRONTEND=noninteractive
# Allow memory headroom on the smallest VM. Never overwrite an existing swap file.
if [[ $(awk '/^MemTotal:/ {print $2}' /proc/meminfo) -lt 900000 ]] &&
   [[ -z $(swapon --noheadings --show) && ! -e /lab.swap ]]; then
    install -m 0600 /dev/null /lab.swap
    dd if=/dev/zero of=/lab.swap bs=1M count=1024 status=none
    mkswap /lab.swap
    swapon /lab.swap
    echo '/lab.swap none swap sw 0 0' >> /etc/fstab
fi

apt-get update
apt-get install -y ca-certificates curl python3
install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/noble.noarmor.gpg -o /usr/share/keyrings/tailscale-archive-keyring.gpg
chmod 0644 /etc/apt/keyrings/docker.asc /usr/share/keyrings/tailscale-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu noble stable" > /etc/apt/sources.list.d/docker.list
echo 'deb [signed-by=/usr/share/keyrings/tailscale-archive-keyring.gpg] https://pkgs.tailscale.com/stable/ubuntu noble main' > /etc/apt/sources.list.d/tailscale.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin tailscale
systemctl enable --now docker tailscaled

echo "Follow the Tailscale sign-in link if prompted. Use the same account on your phone."
tailscale up --hostname=paper-lab
host=$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip(".").lower())')
[[ "$host" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+\.ts\.net$ ]] || { echo 'Enable MagicDNS in Tailscale and run setup again.'; exit 1; }
printf 'LAB_DASHBOARD_HOST=%s\n' "$host" > .env

install -d -m 0700 -o 10001 -g 10001 state desk-state desk-state/briefs liquid-state
install -d -m 0755 -o root -g root controls
if [[ ! -s .secrets/dashboard ]]; then set_password; fi
docker compose config --quiet
docker compose build --pull
# Exercise the installed image and all offline tests before starting the runner.
docker compose run --rm --no-deps -T -e LAB_CONTROLS=/tmp -v "$PWD/tests:/app/tests:ro" -v "$PWD/deploy:/app/deploy:ro" lab python -m unittest discover -q
docker compose up -d --wait --wait-timeout 180
docker compose exec -T lab python -m trading_lab.cloud health
code=$(curl --max-time 10 -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/api/status)
[[ "$code" == 401 ]] || { echo "Stopped setup. Expected password protection, got HTTP $code"; exit 1; }
install -m 0644 deploy/lab-snapshot.{service,timer} /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now lab-snapshot.timer
systemctl start lab-snapshot.service
echo 'Follow any Tailscale link to enable private HTTPS.'
tailscale serve --bg http://127.0.0.1:8765
curl --retry 4 --retry-all-errors --max-time 30 -sS -o /dev/null -w '%{http_code}' "https://$host/api/status" | grep -qx 401
printf '\nPrivate paper dashboard: https://%s/   Username: lab\n' "$host"
