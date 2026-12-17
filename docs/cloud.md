# Run AI Trading Lab on a private server

All three accounts trade virtual dollars only. A new server starts with $100 each. No wallet, exchange account, payment key, domain purchase or trading software is needed. You can keep using [local mode](continuous.md) for free.

## 1. Choose the server

US list prices checked December 16, 2026. Review the final estimate, taxes, available sizes and transfer limits **before approving a purchase**. None of these plans guarantees uninterrupted operation.

| Option | Typical base cost | What matters for this lab |
|---|---:|---|
| [DigitalOcean Basic, Regular](https://www.digitalocean.com/pricing/droplets) | **$4/month** | Short monitored pilot only. One shared vCPU, 512 MiB RAM, 10 GiB SSD, 500 GiB transfer. Use only for this lab. Memory and disk are tight. The installer adds 1 GiB swap on small machines without swap. |
| [DigitalOcean Basic, Regular](https://www.digitalocean.com/pricing/droplets) | **$6/month** | Recommended for continuous collection. 1 GiB RAM and 25 GiB disk leave more room for Ubuntu, growing research data and backup rotation. Still monitor free space. |
| [Google Cloud free tier](https://docs.cloud.google.com/free/docs/free-cloud-features) | About **$3.65/month** | One eligible non-preemptible e2-micro and standard persistent disk within limits, plus [external IPv4 at $0.005/hour](https://cloud.google.com/vpc/network-pricing) for 730 hours. Only 1 GB of eligible outbound data is included. Keeping a dashboard open may exceed that. |
| [Oracle Cloud Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) | **$0** within allowances | Lowest sticker price if you can get capacity. Oracle can reclaim low-usage VMs after a seven-day idle assessment. This lightweight collector may qualify. Keep external backups. |

A sleeping web service or ephemeral filesystem would interrupt collection or lose SQLite state. Use a **single dedicated Ubuntu 24.04 LTS VM** with persistent local storage. Do not run replicas.

### Recommended setup

1. Install [Tailscale](https://tailscale.com/download) on your computer and phone. Sign in on both with the same personal account. Enable two-factor authentication with your identity provider. [Personal](https://tailscale.com/pricing) is free for eligible noncommercial use. Use a private network with only your own devices or restrict access in Tailscale.
2. Once you approve the cost, follow [Create a Droplet](https://docs.digitalocean.com/products/droplets/how-to/create/). Choose **Ubuntu 24.04 LTS**, a nearby region, **Basic → Regular → $6**. Skip paid backups and extras unless you decide otherwise. Use an SSH key if available or a unique generated server password. Leave the public dashboard ports closed. Use a neutral hostname such as `paper-lab`. If the $6 plan is missing, check another region or stop.
3. Select your server and open [Web Console](https://docs.digitalocean.com/products/droplets/how-to/connect-with-console/). The next command goes in **the server console**, separate from your Mac.

For the Google alternative, choose Compute Engine → VM instances → Create instance, Iowa (`us-central1`), Oregon (`us-west1`) or South Carolina (`us-east1`), E2 → e2-micro, standard provisioning, Ubuntu 24.04 LTS, **standard persistent disk** up to 30 GB, ephemeral external IPv4, no extra disks, no HTTP/HTTPS firewall checkboxes. Review billing eligibility and set budget alerts. Connect with the SSH button. Use the same command below.

## Upgrade from Phase 4 or 5

For an existing installation, first export a checked backup as described below. Use the existing checkout in the server console. Do not clone over the current database. If Git reports local changes or a branch conflict, stop and review them before updating.

```bash
cd /opt/ai-trading-lab
sudo git remote set-branches --add origin codex/phase-6 && sudo git fetch origin && sudo git switch -c codex/phase-6 --track origin/codex/phase-6 && sudo bash deploy/setup.sh
```

Use this switch only once from Phase 4 or Phase 5. This preserves the original state directory. No new server or dashboard password is needed. The installer builds three services. Check all three with `sudo docker compose ps`. Read the nightly brief on the dashboard or with `sudo cat desk-state/briefs/latest.txt`. The first brief may describe a day without data.

The desk service can write only its research volume. It receives read-only views of the other databases. The separate liquid collector starts observation-only. For the first upgrade, **before switching branches**, stop all writers with `sudo docker compose stop`, copy the existing state directories to trusted storage and confirm the copy. Review existing controls and retain any STOP file. Never merge independent experiments.

## 2. Paste once

Use a fresh VM. This installs Git, [Docker Engine and Compose](https://docs.docker.com/engine/install/ubuntu/) and [Tailscale](https://pkgs.tailscale.com/stable/) from package repositories, enables the services at boot and prepares the state directory. It runs the offline tests in the built image, starts the collector and checks that anonymous access is denied before setting up HTTPS.

```bash
sudo apt-get update && sudo apt-get install -y git ca-certificates && sudo git clone --single-branch --branch codex/phase-6 https://github.com/mloioli02/ai-trading-lab.git /opt/ai-trading-lab && sudo bash /opt/ai-trading-lab/deploy/setup.sh
```

- Open the Tailscale sign-in link shown in the console on your computer. Approve your own server on the same account. Return to the console.
- Enter a new unique dashboard password twice. Nothing appears as you type. Save it in a password manager. Use 16–128 printable ASCII characters, distinct from the server login. Only a salted PBKDF2 verifier is written to disk.
- Follow any link to enable HTTPS for [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve). Enable MagicDNS if prompted. Certificate issuance can put the machine's DNS name in public certificate logs. **Never enable Funnel or publish port 8765.**
- Bookmark the exact `https://…ts.net/` address printed at the end. With Tailscale connected on each device, open the bookmark and enter username **lab** and your dashboard password. Avoid entering this password over plain HTTP. The private HTTPS proxy forwards only to loopback. The dashboard and its API are read-only. Browsers can cache login credentials, so avoid shared devices.
- Look for **PAPER ONLY**, an advancing heartbeat and **Last backup** after the first cycle. With Tailscale disconnected, a fresh page load should fail. In a private browser window on a connected device, a new login should be required.

If setup was interrupted after cloning, repeat only `sudo bash /opt/ai-trading-lab/deploy/setup.sh`. That preserves the password and database. The server starts a fresh experiment by default. Local databases are never uploaded by Git.

## 3. Read the dashboard

- **Estimated executable value** is cash plus simulated full exits using fresh marks, the configured liquidity cap, impact, slippage and fees. It excludes stale and blocked positions. It is a hypothetical estimate at the last observation. Actual paper exits must still wait for a later qualifying trade.
- **Marked equity** includes every holding at its last observed price, including stale marks. This remains the basis for the chart, unrealized P&L, drawdown and original strategy decisions. **Stale** means no underlying trade in the last 120 seconds. **Blocked** includes fresh positions with a failed latest poll, unmatched mark, insufficient depth or uneconomic exit. Both excluded amounts are gross marks. The positions tab explains each exclusion.
- **Daily performance** updates after completed cycles. Select any of the latest 31 observed UTC days. Each day compares the first cycle's opening state with the latest completed state, including partial days. Cycles crossing midnight belong to the completion day. The longest gap measures time between cycles within that day. All daily rows remain in SQLite. Missing days are left blank. A crash during a cycle can leave committed trades outside its daily counters.
- **System & market data** shows heartbeat, startup, discovery, latest trade, observed liquidity coverage, disk space and backup time. Check the feed log for failed or stale requests. A healthy process may have no usable quotes. Reports stay on the dashboard and in SQLite. There is no outbound messaging service.

See [data sources and observations](feeds.md) and the [simulation rules](continuous.md).

## Maintenance and recovery

Use the server console. Every command below assumes you first run `cd /opt/ai-trading-lab`.

| Task | Command |
|---|---|
| Check status | `sudo docker compose ps` and `sudo tailscale serve status` |
| Inspect the latest cycles | `sudo docker compose logs --tail 30 lab` |
| Change or reset the dashboard password | `sudo bash deploy/setup.sh password` |
| Pause or resume the experiment | `sudo docker compose stop` or `sudo docker compose up -d --wait` |
| Update the published branch after reviewing changes | `sudo git pull --ff-only && sudo bash deploy/setup.sh` |
| See backups and free space | `sudo ls -lh state/backups && df -h /opt` |

Docker uses [unless-stopped](https://docs.docker.com/engine/containers/start-containers-automatically/). After a host reboot or process crash, the runner loads the same database. Manually stopped containers stay stopped. The in-process watchdog exits after three consecutive failed minute checks for protected HTTP access or runner progress. Docker health status alone does not trigger restarts. A provider outage instead triggers per-source backoff. No trades are assumed during gaps. SQLite WAL recovery retains committed observations, orders and portfolio updates. The lock prevents duplicate cloud writers. Do not run the local CLI against this live database.

[Tailscale Serve in background mode](https://tailscale.com/docs/reference/tailscale-cli/serve) persists across restarts. If the bookmark fails, check that both devices are connected, the server is on and its [device key hasn't expired](https://tailscale.com/docs/features/access-control/key-expiry). Reauthenticate with `sudo tailscale up --force-reauth --hostname=paper-lab` from the cloud console if required. Run setup again after any DNS name change. After eight bad password attempts, wait a minute. If feeds fail, check the dashboard log and allow the cooldown to expire.

### Backups

Phase 6 automatically takes a three-service snapshot on install and at 01:00 UTC daily. Run these checks on the server.

```bash
sudo systemctl list-timers lab-snapshot.timer
sudo systemctl status lab-snapshot.service --no-pager
sudo ls -1 snapshots
df -h /opt
```

A completed oneshot service may show inactive with status 0. To create another set, run `sudo systemctl start lab-snapshot.service`. Keep at least one full database set worth of free space beyond existing snapshots plus enough for normal growth. Only the newest three dated sets are retained. Rollback directories require manual review. Backups briefly block database writes. If the service fails, inspect `sudo journalctl -u lab-snapshot.service -n 30` and verify disk space. Last backup on the dashboard refers only to the original simulator.

On your computer replace SERVER_IP and SET_NAME with your server address and the complete set-… name shown above. Store the copy privately.

```bash
scp -r root@SERVER_IP:/opt/ai-trading-lab/snapshots/SET_NAME .
```

To restore all services on the same server, enter the commands below from the checkout. To recover elsewhere, first install on the new server, recreate operator controls and transfer the complete checked set to its snapshots directory with the same name. Keep the password verifier and controls separate. Confirm the correct date before typing RESTORE. Restoring old research state can lose later decisions. Preserve the latest registry and any rollback copy, and never reopen a previously evaluated study.

```bash
sudo python3 deploy/snapshot.py --verify snapshots/SET_NAME
sudo bash deploy/recover.sh snapshots/SET_NAME
sudo docker compose ps
```

### Legacy single-portfolio-service backup

The persistent file is `/opt/ai-trading-lab/state/live.sqlite3`. The first completed cloud cycle each UTC day writes a consistent SQLite online backup under `state/backups/`, checks it and keeps the latest three dated files. Keep ample disk space for the growing database, three backups and a temporary copy. Logs rotate. Trade history is retained. **A lost or destroyed VM can lose every local copy.** Copy checked backups to a trusted computer regularly. Never copy only the active database while the runner is writing.

For the recommended Droplet with root SSH enabled, list dated backups in the console, then run this on your own computer, replacing the IP and date with the actual values. Use your server login, never the dashboard password.

```bash
scp root@SERVER_IP:/opt/ai-trading-lab/state/backups/live-YYYY-MM-DD.sqlite3 ./lab-backup.sqlite3
```

To restore a dated backup, run the following on the server with the actual date. Check the date before typing `RESTORE`. This stops the runner, moves the previous database and sidecars to a recovery folder, restores the checked copy and restarts. Work since that backup stays in the archived database. Never merge two independent experiments.

```bash
cd /opt/ai-trading-lab
sudo bash deploy/restore.sh state/backups/live-YYYY-MM-DD.sqlite3
```

For a move to a new server, install as above and use `scp ./lab-backup.sqlite3 root@SERVER_IP:/root/import.sqlite3` from your computer. Then run `sudo bash deploy/restore.sh /root/import.sqlite3` from the repository directory on the server. A stopped local Phase 3 database can also be imported after making a consistent standalone SQLite backup. Only import trusted snapshots.

Keep Ubuntu patched. Export backups before destroying a server. Stopping Docker or powering off a Droplet does not end hosting charges. Review [DigitalOcean billing](https://docs.digitalocean.com/products/droplets/details/pricing/) before deleting any resources.
