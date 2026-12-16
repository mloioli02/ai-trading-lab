"""Offline checks against selected fields from public Dec 16, 2026 responses."""

import csv
import json
import tempfile
import unittest
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from trading_lab.engine import Experiment, Order, accounts
from trading_lab.history import Observation, observations, parse_time, validate_mint
from trading_lab.pump import COLUMNS, capture, concentration, launches, metric, pool_for, snapshot
from trading_lab.replay import replay
from trading_lab.strategies import Memory

DATA = json.loads((Path(__file__).parent / "fixtures/pump_excerpt.json").read_text(),
                  parse_float=Decimal)
QUOTE = DATA["quote"]
MINT = QUOTE["mint"]
LAUNCH = launches(DATA["events"])["launches"][MINT]
PAIR = DATA["pair"]
TIME = parse_time(QUOTE["as_of"])


class AdapterTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.output = Path(root.name) / "bars.csv"
        self.db = self.output.with_suffix(".sqlite3")

    def write(self, *rows):
        with self.output.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)

    def test_snapshot_features_and_no_invented_data(self):
        row = snapshot(LAUNCH, QUOTE, [PAIR], {}, TIME)
        self.write(row)
        bar = next(observations(self.output.read_text().splitlines()))
        self.assertEqual(bar.mint, MINT)
        self.assertEqual(bar.close, QUOTE["price_usd"])
        self.assertEqual(bar.features["age_seconds"], "582")
        self.assertEqual(bar.features["market_cap_usd"], str(QUOTE["market_cap_usd"]))
        self.assertEqual(bar.features["dev_sold_sol"], "4.92")
        self.assertEqual(bar.features["early_buy_share"], "0.3513")
        self.assertNotIn("bundled_supply_share", bar.features)
        self.assertNotIn("top10_share", bar.features)
        # The two reported prices differ by over 10%. Do not borrow that liquidity.
        self.assertIsNone(bar.liquidity_usd)
        result = replay(self.output, "PUMP-USD", self.db)
        self.assertIsNotNone(result.accounts[1].memory)

    def test_missing_and_invalid_fields_are_not_zero(self):
        self.assertEqual(metric(0, share=True), "0")
        for x in [None, "keyed calls only", "NaN", "-1", "1.2062"]:
            self.assertIsNone(metric(x, share=True))
        row = snapshot(LAUNCH, {**QUOTE, "supply_source": "default"}, [], {}, TIME)
        self.assertNotIn("market_cap_usd", row)

    def test_wrong_address_or_stale_data_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_mint("../invalid")
        with self.assertRaises(ValueError):
            snapshot(LAUNCH, {**QUOTE, "mint": DATA["screen"]["mint"]}, [], {}, TIME)
        with self.assertRaises(ValueError):
            snapshot(LAUNCH, QUOTE, [], {}, TIME + timedelta(minutes=3))
        with self.assertRaises(ValueError):
            snapshot(LAUNCH, QUOTE, [], {}, TIME - timedelta(seconds=1))

    def test_matching_pool_and_real_liquidity_bound(self):
        price = Decimal(PAIR["priceUsd"])
        pool = pool_for([PAIR], MINT, "pumpswap", price)
        liquidity = Decimal(pool["liquidity_usd"])
        self.assertEqual(liquidity, PAIR["liquidity"]["usd"])
        for pairs, mint, venue in [([PAIR], MINT, "curve"), ([PAIR, PAIR], MINT, "pumpswap"),
                                    ([PAIR], DATA["screen"]["mint"], "pumpswap")]:
            self.assertFalse(pool_for(pairs, mint, venue, price))
        for fraction, accepted in [(".01", True), (".0001", False)]:
            trader = accounts(Memory(), Experiment(liquidity_fraction=Decimal(fraction)))[0]
            trader.pending = Order(parse_time(LAUNCH["launched_at"]), "buy", "strategy")
            fill = trader.step(Observation(TIME, price, mint=MINT, liquidity_usd=liquidity))
            self.assertEqual(bool(fill), accepted)
            if not accepted:
                self.assertEqual(trader.rejected, "liquidity_limit")
                self.assertEqual(trader.cash, 100)

    def test_concentration_only_from_fresh_matching_screen(self):
        item = DATA["screen"]
        screen = {"as_of": DATA["screen_as_of"], "near": [item]}
        observed = parse_time(screen["as_of"])
        info = concentration(screen, item["mint"], observed)
        self.assertEqual(Decimal(info["top10_share"]), item["top10_share"])
        self.assertEqual(concentration(screen, MINT, observed), {})
        for delta in (-1, 121):
            self.assertEqual(concentration(screen, item["mint"],
                                           observed + timedelta(seconds=delta)), {})

    def test_provider_failure_never_retries_or_writes(self):
        for code in (402, 429):
            error = HTTPError("https://pumpdata.fun", code, "unavailable", {}, None)
            with patch("trading_lab.pump.read_json", side_effect=error) as request:
                with self.assertRaises(HTTPError):
                    capture(LAUNCH, self.output)
                request.assert_called_once_with(f"https://pumpdata.fun/now/{MINT}.json")
                self.assertFalse(self.output.exists())

    def test_deduplication_and_only_keyless_get_endpoints(self):
        with patch("trading_lab.pump.datetime") as clock, \
                patch("trading_lab.pump.read_json", side_effect=[QUOTE, [PAIR], {}] * 2) as get, \
                patch("builtins.print"):
            clock.now.return_value = TIME
            capture(LAUNCH, self.output)
            clock.now.return_value = TIME + timedelta(seconds=1)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                capture(LAUNCH, self.output)
        self.assertEqual(len(list(observations(self.output.read_text().splitlines()))), 1)
        self.assertEqual([c.args[0] for c in get.call_args_list], [
            f"https://pumpdata.fun/now/{MINT}.json",
            f"https://api.dexscreener.com/token-pairs/v1/solana/{MINT}",
            "https://pumpdata.fun/screener.json",
        ] * 2)

    def test_mint_scopes_replay_and_memory(self):
        earlier = DATA["earlier_quote"]
        other = earlier["mint"]
        scan = launches(DATA["events"])["launches"][other]
        a = snapshot(scan, earlier, [], {}, parse_time(earlier["as_of"]))
        b = snapshot(LAUNCH, QUOTE, [], {}, TIME)
        self.write(a, b)
        with self.assertRaisesRegex(ValueError, "one mint"):
            replay(self.output, "PUMP-USD", self.db)
        self.write(a)
        result = replay(self.output, "PUMP-USD", self.db)
        self.write(b)
        with self.assertRaisesRegex(ValueError, "same market and mint"):
            replay(self.output, "PUMP-USD", self.db, result.run_id)

    def test_unpriced_thin_market_stops_before_writing(self):
        thin = DATA["thin_quote"]
        with self.assertRaisesRegex(ValueError, "missing positive"):
            snapshot({"mint": thin["mint"]}, thin, [], {}, parse_time(thin["as_of"]))

    def test_inconsistent_timestamps_and_shares_in_csv(self):
        row = snapshot(LAUNCH, QUOTE, [], {}, TIME)
        for bad in (dict(launched_at=(TIME + timedelta(seconds=1)).isoformat()),
                    dict(bundled_supply_share="1.2062"), dict(top10_share="NaN"),
                    dict(liquidity_usd="-1")):
            self.write({**row, **bad})
            with self.assertRaises(ValueError):
                replay(self.output, "PUMP-USD", self.db)
