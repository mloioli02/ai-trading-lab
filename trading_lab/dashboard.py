"""Read-only loopback dashboard. Never expose a filesystem or provider proxy."""

import json
import sqlite3
import time
from contextlib import closing
from decimal import Decimal as D
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .portfolio import NAMES, equity, get, portfolios


def report(db, now):
    data = {"accounts": [], "positions": [], "orders": []}
    states = portfolios(db)
    for name in NAMES:
        state = states[name]
        value = equity(state)
        unrealized = sum(D(p["qty"]) * D(p["mark"]) - D(p["basis"]) for p in state["positions"].values())
        data["accounts"].append({
            "name": name, "cash": state["cash"], "equity": str(value),
            "realized": state["realized"], "unrealized": str(unrealized),
            "drawdown": state["max_dd"], "halted": state["halted"],
            "closed": state["closed"], "wins": state["wins"]})
        for mint, p in state["positions"].items():
            data["positions"].append({"name": name, "mint": mint, **p,
                "unrealized": str(D(p["qty"]) * D(p["mark"]) - D(p["basis"])),
                "stale": now - p.get("trade_time", p["updated"]) > 120})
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
    data["health"].update(dict(db.execute("""SELECT count(*) AS quotes,
        count(DISTINCT mint) AS sampled, count(depth) AS liquid FROM ticks""").fetchone()))
    data["health"]["stale"] = now - get(db, "last_observation", 0) > 120
    data["health"]["now"] = now
    return data


def server(path, port):
    page = Path(__file__).with_name("dashboard.html").read_bytes()
    uri = path.resolve().as_uri() + "?mode=ro"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
                self.send_error(403)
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
