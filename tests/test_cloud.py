"""Offline verification using real recorded provider data and a temporary loopback server."""
import base64
import gzip
import json
import os
import secrets
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from datetime import timedelta
from decimal import Decimal as D
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from trading_lab import access, cloud
from trading_lab.dashboard import report, server
from trading_lab.feeds import Batch, BATCH, GECKO, gecko_pools, last_swap, pair_map, supplement
from trading_lab.history import parse_time
from trading_lab.live import Reader, run, sample
from trading_lab.portfolio import Rules, connect, dump, get, observe, portfolios, put
from trading_lab.reporting import daily_rows, record_cycle, snapshot
from tests.test_live import BARS, FIXTURES, MINT

POOL = json.loads((FIXTURES / "pool_excerpt.json").read_text())
PAIR, TRADE = POOL["pair"], POOL["trade"]
TOKEN = PAIR["baseToken"]["address"]
AT = parse_time(TRADE["block_timestamp"])


class Database(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "lab.sqlite3"
        self.db = connect(self.path)
        self.addCleanup(self.db.close)
        self.now = BARS[5].timestamp.timestamp()

    def open_positions(self):
        for bar in BARS[:6]:
            observe(self.db, bar, Rules())


class Reporting(Database):
    def test_fresh_exits_and_stale_marks(self):
        self.open_positions()
        original = portfolios(self.db)
        fresh = report(self.db, self.now)
        a = fresh["accounts"][0]
        self.assertLess(D(a["cash"]), D(a["executable"]))
        self.assertLess(D(a["executable"]), D(a["equity"]))
        self.assertEqual(fresh["positions"][0]["exit_status"], "eligible")
        stale = report(self.db, self.now + 121)
        b = stale["accounts"][0]
        self.assertEqual(D(b["cash"]), D(b["executable"]))
        self.assertAlmostEqual(D(b["stale_value"]) + D(b["cash"]), D(a["equity"]))
        self.assertIsNone(stale["positions"][0]["exit_net"])
        self.assertEqual(portfolios(self.db), original)

    def test_unavailable_depth_or_poll_blocks_fresh_exit(self):
        self.open_positions()
        with self.db:
            self.db.execute("INSERT INTO launches(mint,polled,last_error) VALUES(?,?,?)",
                            (MINT, self.now, "unavailable"))
        self.assertEqual(report(self.db, self.now)["positions"][0]["exit_status"], "quote unavailable")
        with self.db:
            self.db.execute("UPDATE launches SET last_error=NULL")
            self.db.execute("UPDATE ticks SET depth=NULL")
        view = report(self.db, self.now)
        a = view["accounts"][0]
        self.assertEqual(view["positions"][0]["exit_status"], "no executable liquidity")
        self.assertEqual(D(a["executable"]), D(a["cash"]))
        self.assertGreater(D(a["blocked_value"]), 0)
        self.assertEqual(D(a["stale_value"]), 0)

    def test_daily_across_restart_and_missing_day(self):
        opening = snapshot(self.db, self.now)
        self.open_positions()
        summary = dict(accepted=6, attempts=6, errors=0, completed=self.now)
        with self.db:
            record_cycle(self.db, self.now - 60, opening, summary)
        with closing(connect(self.path)) as other, other:
            current = snapshot(other, self.now)
            for offset in (180, 172800):
                record_cycle(other, self.now + offset, current,
                             dict(accepted=0, attempts=1, errors=1, completed=self.now + offset))
        today, previous = daily_rows(self.db)
        self.assertEqual(today["cycles"], 1)
        self.assertEqual(previous["attempts"], 7)
        self.assertEqual(previous["errors"], 1)
        self.assertEqual(previous["longest_gap"], 180)
        self.assertEqual(previous["opening"], opening)
        self.assertLess(D(previous["accounts"]["baseline"]["change"]), 0)
        self.assertGreater(D(today["accounts"]["memory"]["stale_value"]), 0)

    def test_read_only_legacy_and_upgrade(self):
        self.open_positions()
        states = portfolios(self.db)
        self.db.execute("DROP TABLE daily")
        self.assertEqual(report(self.db, self.now)["daily"], [])
        with closing(connect(self.path)) as upgraded:
            self.assertEqual(portfolios(upgraded), states)
            self.assertEqual(daily_rows(upgraded), [])

    def test_online_backup_and_rotation(self):
        self.open_positions()
        folder = self.root / "backups"
        for day in range(4):
            cloud.backup(self.db, folder, self.now + day * 86400)
        files = sorted(folder.glob("*.sqlite3"))
        self.assertEqual(len(files), 3)
        with closing(sqlite3.connect(files[-1])) as saved:
            saved.row_factory = sqlite3.Row
            self.assertEqual(saved.execute("PRAGMA quick_check").fetchone()[0], "ok")
            self.assertEqual(portfolios(saved), portfolios(self.db))
        self.assertEqual(get(self.db, "last_backup"), self.now + 3 * 86400)

    def test_health_warns_on_gaps_and_backup_failure(self):
        with self.db:
            put(self.db, "running", True)
            put(self.db, "backup_error", "failure")
        alerts = report(self.db, self.now)["health"]["alerts"]
        for warning in ["Backup failed", "Runner heartbeat overdue", "Launch feed delayed"]:
            self.assertIn(warning, alerts)


class Security(Database):
    def test_cloud_cycle_restarts_during_feed_outage(self):
        secret = self.root / "verifier"
        access.create(secret, secrets.token_urlsafe(24))
        env = dict(LAB_PASSWORD_FILE=str(secret), LAB_CLOUD="1", LAB_DASHBOARD_HOST="lab.example.ts.net")
        self.open_positions()
        original = portfolios(self.db)
        with patch.dict(os.environ, env), patch.object(cloud, "DATA", self.root), \
                patch.object(Reader, "fetch", side_effect=TimeoutError("offline")), patch("builtins.print"):
            for _ in range(2):
                run(self.path, Rules(), 60, 1, 1, 0)
        self.assertEqual(portfolios(self.db), original)
        self.assertTrue(get(self.db, "protected"))
        self.assertFalse(get(self.db, "running"))
        self.assertTrue(get(self.db, "last_backup"))
        self.assertEqual(len(list((self.root / "backups").glob("*.sqlite3"))), 1)
        self.assertEqual(daily_rows(self.db)[0]["cycles"], 2)

    def test_missing_verifier_and_invalid_host_fail_closed(self):
        for env in ({"LAB_CLOUD": "1"}, {"LAB_DASHBOARD_HOST": "lab.example.ts.net"},
                    {"LAB_PASSWORD_FILE": "absent", "LAB_DASHBOARD_HOST": "public.example"}):
            with patch.dict(os.environ, env, clear=True), self.assertRaises(ValueError):
                server(self.path, 0)

    def test_protected_loopback_and_progress(self):
        password = secrets.token_urlsafe(24)
        secret = self.root / "verifier"
        access.create(secret, password)
        self.assertNotIn(password, secret.read_text())
        self.assertEqual(secret.stat().st_mode & 0o077, 0)
        host = "paper-lab.example.ts.net"
        env = dict(LAB_PASSWORD_FILE=str(secret), LAB_CLOUD="1", LAB_DASHBOARD_HOST=host)
        with patch.dict(os.environ, env), server(self.path, 0) as http:
            self.assertEqual(http.server_address[0], "127.0.0.1")
            worker = threading.Thread(target=http.serve_forever, daemon=True)
            worker.start()

            def request(path, key=None, domain=host):
                headers = {"Host": domain, "Accept-Encoding": "gzip"}
                if key:
                    headers["Authorization"] = "Basic " + base64.b64encode(("lab:" + key).encode()).decode()
                with closing(HTTPConnection("127.0.0.1", http.server_port, timeout=5)) as conn:
                    conn.request("GET", path, headers=headers)
                    response = conn.getresponse()
                    body = response.read()
                    if response.status == 200:
                        self.assertEqual(response.getheader("Content-Encoding"), "gzip")
                        body = gzip.decompress(body)
                    return response.status, body
            try:
                for route in ["/", "/api/status", "/state/live.sqlite3"]:
                    self.assertEqual(request(route)[0], 401)
                self.assertEqual(request("/", password, "unknown.invalid")[0], 403)
                self.assertEqual(request("/", "bad")[0], 401)
                self.assertEqual(request("/", password)[0], 200)
                code, body = request("/api/status", password)
                self.assertEqual(code, 200)
                self.assertEqual(len(json.loads(body)["accounts"]), 3)
                self.assertEqual(request("/.secrets/dashboard", password)[0], 404)
                with self.db:
                    for key in ["protected", "running"]:
                        put(self.db, key, True)
                    put(self.db, "heartbeat", self.now)
                self.assertTrue(cloud.healthy(self.path, http.server_port, self.now))
                self.assertFalse(cloud.healthy(self.path, http.server_port, self.now + 300))
            finally:
                http.shutdown()
                worker.join()

    def test_watchdog_exits_only_after_consecutive_misses(self):
        with patch("trading_lab.cloud.time.sleep"), patch("builtins.print"), \
                patch("trading_lab.cloud.healthy", side_effect=[False, False, True, False, False, False]) as check, \
                patch("trading_lab.cloud.os._exit", side_effect=SystemExit(1)):
            with self.assertRaises(SystemExit):
                cloud.watchdog()
            self.assertEqual(check.call_count, 6)

    def test_invalid_password_throttled(self):
        secret = self.root / "secret"
        with self.assertRaises(ValueError):
            access.create(secret, "too short")
        access.create(secret, secrets.token_urlsafe(20))
        verifier = access.Access(secret)
        auth = "Basic " + base64.b64encode(b"lab:wrong").decode()
        with patch("trading_lab.access.derive", return_value=b"wrong"):
            for _ in range(8):
                self.assertEqual(verifier.check(auth), 401)
            self.assertEqual(verifier.check(auth), 429)


class Feeds(Database):
    def test_exact_pool_no_virtual_liquidity(self):
        self.assertFalse(pair_map([PAIR, PAIR], [TOKEN]))
        pairs = pair_map([PAIR], [TOKEN])
        pools = gecko_pools({"data": [POOL["pool"]]}, pairs)
        data = dict(venue="curve", close=TRADE["price_to_in_usd"])
        supplement(data, PAIR, pools[TOKEN])
        self.assertNotIn("liquidity_usd", data)
        wrong = dict(POOL["pool"], id="solana_" + MINT)
        self.assertFalse(gecko_pools({"data": [wrong]}, pairs))

    def test_verified_pumpswap_depth_only_when_missing(self):
        pair = POOL["swap_pair"]
        token = pair["baseToken"]["address"]
        pools = gecko_pools({"data": [POOL["swap_pool"]]}, pair_map([pair], [token]))
        data = dict(venue="pumpswap", close=pair["priceUsd"])
        supplement(data, pair, pools[token])
        self.assertEqual(data["liquidity_usd"], pools[token]["reserve_in_usd"])
        self.assertEqual(data["depth_source"], "geckoterminal")
        data["liquidity_usd"] = "0"
        supplement(data, pair, pools[token])
        self.assertEqual(data["liquidity_usd"], "0")

    def test_timestamp_and_mint_checks(self):
        payload = {"data": [{"attributes": TRADE}]}
        self.assertEqual(last_swap(payload, TOKEN, PAIR, AT)["last_trade"], AT.isoformat())
        for mint, seconds in [(MINT, 0), (TOKEN, -1), (TOKEN, 121)]:
            with self.assertRaises(ValueError):
                last_swap(payload, mint, PAIR, AT + timedelta(seconds=seconds))
        with self.assertRaises(ValueError):
            last_swap({"data": [{"attributes": {}}]}, TOKEN, PAIR, AT)

    def test_primary_outage_and_bounded_fallback(self):
        def fetch(url):
            if url == BATCH + TOKEN:
                return [PAIR]
            if url == GECKO + "multi/" + PAIR["pairAddress"]:
                return {"data": [POOL["pool"]]}
            if url == GECKO + PAIR["pairAddress"] + "/trades":
                return {"data": [{"attributes": TRADE}]}
            raise TimeoutError("offline")
        with self.db:
            self.db.execute("INSERT INTO launches(mint,record) VALUES(?,?)", (TOKEN, dump(POOL["launch"])))
        with patch("trading_lab.feeds.datetime") as feed, patch("trading_lab.live.datetime") as live:
            feed.now.return_value = live.now.return_value = AT
            batch = Batch(fetch, [TOKEN], self.fail)
            sample(self.db, fetch, TOKEN, {}, Rules(), batch)
            row = self.db.execute("SELECT * FROM ticks").fetchone()
            self.assertEqual(json.loads(row["features"])["source"], "geckoterminal")
            self.assertIsNone(row["depth"])
            with self.assertRaisesRegex(ValueError, "repeated"):
                sample(self.db, fetch, TOKEN, {}, Rules(), batch)
            with self.assertRaisesRegex(ValueError, "no additional"):
                batch.alternate(TOKEN)

    def test_gecko_pacing_is_independent(self):
        with patch("trading_lab.live.read_json", return_value={}):
            Reader(self.db).fetch(GECKO + "multi/" + PAIR["pairAddress"])
        self.assertGreater(get(self.db, "gecko_next"), time.time() + 6)
        self.assertIsNone(get(self.db, "pump_next"))
        self.assertIsNone(get(self.db, "dex_next"))
