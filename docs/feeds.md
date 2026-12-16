# Free data sources and checks

Checked December 16, 2026. These are public, read-only data requests. The lab has no execution client. Quotes, depth and coverage are observations, with no guarantee of availability or profit.

| Source | Access and limits | Decision |
|---|---|---|
| [PumpData](https://pumpdata.fun/pump-fun-api) | Free public creation events and per-mint snapshots. No numeric quota confirmed for these keyless reads. Some fields and screener responses require keys. | Primary source for discovery, last trade, USD price, venue, launch metadata, supply-based capitalization and optional concentration. Minimum two seconds between requests. Missing fields remain unknown. |
| [DEX Screener](https://docs.dexscreener.com/api/reference) | Free public token lookup, 300 requests/minute on the token endpoints, up to 30 mint addresses in a batch. | One batch for matching SOL pools per cycle, with individual reads when missing or older than 60 seconds. Provides venue, pair address, USD mark and sometimes liquidity. Pool creation is not a trade timestamp. |
| [GeckoTerminal API v2](https://api.geckoterminal.com/docs/index.html) | Free keyless beta, approximately 10 calls/minute with one-minute caching. | One batch of up to 20 matched pools plus at most two individual trade calls per cycle. Minimum seven seconds between calls. Only accept a matching mint and wrapped SOL swap with an actual block timestamp and an explicit non-anomalous flag. Use alternate prices on primary transport failure, backoff or a stale timestamped live quote. |
| [Jupiter Price V3](https://developers.jup.ag/docs/price) | Up to 50 mints, [keyless and free-key limits](https://developers.jup.ag/pricing) of 0.5 and 1 request/second respectively. | Evaluated only. The response includes a USD price, block ID and liquidity. Creation time does not timestamp the latest swap. Aggregate liquidity cannot establish executable depth at a specific venue. |

The default cycle remains 60 seconds. Batching reduces serial pool requests when matches are available. Backoff, stale data and extra lookups can still extend a cycle. There is no evidence of a sustained speedup or a guaranteed increase in usable quotes. Free sources share upstream risks. No alternate feed supplies reliable historical records for an outage.

The runner requires an unambiguous Solana Pump.fun or PumpSwap pair against wrapped SOL for batch enrichment. Prices must satisfy the original timestamp checks and be strictly newer than the last accepted trade. The same observation drives all three strategies. Provider trade timestamps may differ in precision. A switch between providers may also move the mark because a swap's average execution price and an indicative last price can differ.

Only missing depth can be supplemented. GeckoTerminal must identify the exact PumpSwap pool, venue and token pair and show a USD price within 10% of the accepted mark. Curve reserve estimates may include virtual liquidity and are excluded from this supplement. Explicit zero depth stays zero. Reported liquidity and reserves are proxies, not verified sell quotes. The provider may cache a pool without giving a separate depth timestamp. The runner records `source` and, when available, `depth_source` in the live tick features. It never treats token capitalization, volume or launch age as depth.

## Observations

In a six-mint public check, DEX Screener matched five and Jupiter returned six prices. GeckoTerminal identified five corresponding curves. A separate PumpSwap pool matched across DEX Screener and GeckoTerminal. The [test excerpt](../tests/fixtures/pool_excerpt.json) retains only selected fields from these provider responses, a real GeckoTerminal swap and PumpData launch metadata. It excludes transaction hashes and wallet details. The tests use recorded observations, including deliberately absent fields and time shifts for failure cases.

A separate two-cycle run discovered 420 launches and accepted nine of twelve attempted quotes across five mints. Two quotes included liquidity. Three attempts lacked a qualifying fresh quote. All accepted prices in that run came from PumpData. The alternate path was exercised offline with a recorded trade. No fills completed. These checks do not measure expected returns or long-run service availability.
