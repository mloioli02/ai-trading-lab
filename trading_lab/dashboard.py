"""Read-only loopback dashboard. Never expose a filesystem or provider proxy."""

import gzip
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from decimal import Decimal as D
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .access import Access
from .shadow import evidence
from .reporting import daily_rows, refresh_stats, stored_rules, system_health, valuation
from .portfolio import NAMES, equity, get, portfolios


def report(db, now):
    data = {"accounts": [], "positions": [], "orders": []}
    states = portfolios(db)
    rules = stored_rules(db)
    data["research"] = evidence()
    data["execution"] = dict(fee=float(rules.fee), fixed=float(rules.fixed),
                             slip=float(rules.slippage))
    data["daily"] = daily_rows(db)
    for name in NAMES:
        state = states[name]
        value = equity(state)
        totals, positions = valuation(db, state, now, rules)
        unrealized = sum(D(p["qty"]) * D(p["mark"]) - D(p["basis"]) for p in state["positions"].values())
        data["accounts"].append({
            **totals, "name": name, "cash": state["cash"], "equity": str(value),
            "realized": state["realized"], "unrealized": str(unrealized),
            "drawdown": state["max_dd"], "halted": state["halted"],
            "closed": state["closed"], "wins": state["wins"]})
        for mint, p in state["positions"].items():
            data["positions"].append({"name": name, "mint": mint, **p, **positions[mint],
                "unrealized": str(D(p["qty"]) * D(p["mark"]) - D(p["basis"])),
                "stale": positions[mint]["exit_status"] == "stale"})
        for mint, order in state["pending"].items():
            data["orders"].append({"name": name, "mint": mint, **order})
    data["curve"] = [dict(row) for row in db.execute(
        "SELECT stamp,name,equity FROM curve ORDER BY rowid DESC LIMIT 1800")][::-1]
    for key, where in (("trades", "kind='sell'"), ("rejections", "kind IN ('veto','reject')"),
                       ("vetoes", "kind='veto'"),
                       ("decisions", "kind='signal' AND name='memory'"), ("failed", "kind='failed'")):
        data[key] = [dict(r) for r in db.execute(
            f"SELECT * FROM journal WHERE {where} ORDER BY id DESC LIMIT 100")]
    data["incidents"] = [dict(r) for r in db.execute(
        "SELECT * FROM incidents ORDER BY rowid DESC LIMIT 12")]
    data["health"] = {k: get(db, k) for k in (
        "seen", "watching", "last_observation", "heartbeat", "started", "last_cycle",
        "backlog", "discovery", "pump_blocked", "dex_blocked", "running", "attempts", "rules")}
    data["health"].update(get(db, "coverage") or refresh_stats(db))
    data["health"].update(system_health(db, now))
    data["health"]["now"] = now
    folder = os.getenv("LAB_BRIEFS")
    if folder:
        try:
            path = Path(folder) / "latest.txt"
            if not path.is_file() or path.is_symlink():
                raise OSError("no regular report")
            with open(path, encoding="utf-8", opener=lambda name, flags: os.open(
                    name, flags | getattr(os, "O_NOFOLLOW", 0))) as f:
                data["brief"] = f.read(16000)
        except (OSError, UnicodeError):
            data["brief"] = "No completed UTC brief available."
    return data


def server(path, port):
    verifier = os.getenv("LAB_PASSWORD_FILE")
    domain = os.getenv("LAB_DASHBOARD_HOST", "").rstrip(".").lower()
    if (domain or os.getenv("LAB_CLOUD")) and not verifier:
        raise ValueError("Cloud access requires a dashboard password file")
    if domain and not re.fullmatch(r"[a-z0-9-]+(?:[.][a-z0-9-]+)+[.]ts[.]net", domain):
        raise ValueError("Expected the private Tailscale DNS name")
    access = Access(Path(verifier)) if verifier else None
    hosts = {"127.0.0.1", "localhost"}
    if domain:
        hosts.add(domain)
    page = Path(__file__).with_name("dashboard.html").read_bytes()
    uri = path.resolve().as_uri() + "?mode=ro"

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def do_GET(self):
            if self.headers.get("Host", "").lower().split(":")[0] not in hosts:
                self.send_error(403)
                return
            if access:
                code = access.check(self.headers.get("Authorization"))
                if code != 200:
                    self.send_response(code)
                    if code == 401:
                        self.send_header("WWW-Authenticate", 'Basic realm="AI Trading Lab"')
                    else:
                        self.send_header("Retry-After", "60")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            if self.path == "/":
                body, mime = page, "text/html"
            elif self.path == "/api/status":
                with closing(sqlite3.connect(uri, uri=True)) as db:
                    db.row_factory = sqlite3.Row
                    db.execute("BEGIN")
                    body = json.dumps(report(db, time.time()), allow_nan=False).encode()
                    mime = "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Vary", "Accept-Encoding")
            if "gzip" in [v.strip() for v in self.headers.get("Accept-Encoding", "").split(",")]:
                body = gzip.compress(body, compresslevel=3)
                self.send_header("Content-Encoding", "gzip")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    """Inspect a previous lab database without starting the market reader."""
    import argparse
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("db", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not args.db.is_file() or not 0 <= args.port <= 65535:
        parser.error("choose an existing lab database and a valid local port")
    with server(args.db, args.port) as http:
        print(f"Read-only paper dashboard · http://127.0.0.1:{http.server_port}", flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
