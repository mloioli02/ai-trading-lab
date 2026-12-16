# Phase 5 research and data audit

Run date 2026-12-16 UTC. Paper research only. No paid requests or orders. See [the desk guide](desk.md) for the decision rules and reproduction steps.

## Why 420 launches led to no fills

The retained Phase 4 smoke database shows 420 discovered mints, six selected and six polled. The watchlist sampled 1.43% of discovery and stayed with those six through both cycles. It favors recent, high reported market capitalization, so the coverage figures are conditional on that selection. The remaining 414 were never requested.

Of 12 attempts, nine distinct fresh trades passed across five mints. Two attempts lacked a fresh matching pool trade and one timestamp was stale or inconsistent. Only two accepted ticks had compatible depth, both on the same PumpSwap mint. Four strategy decisions rejected missing liquidity. Control and memory queued one buy each on the final cycle. The experiment ended before a later trade could fill either order. There were no failed fills in that run. The conservative strategy needed more consecutive rises than two observations could demonstrate.

## Three further rounds

The read-only probe selected six high-cap mints from a different page of 363 launches. It repeated the same sample at approximately one-minute starts. These timings measure request through JSON parsing on one machine. They exclude intentional pacing. P95 is the nearest rank, often the sample maximum. A successful response can contain no usable data.

| Endpoint | Responses / requests | Median / p95 ms | Prices / opportunities | Fresh | Depth |
|---|---:|---:|---:|---:|---:|
| PumpData discovery | 1 / 1 | 436 / 436 | — | — | — |
| PumpData now + matched pools | 18 / 18 | 212 / 542 | 18 / 18 | 11 distinct | 3 fresh with depth |
| DEX Screener batch | 3 / 3 | 244 / 262 | 18 / 18 | unknown | 6 |
| GeckoTerminal multi-pool | 3 / 3 | 390 / 880 | 18 / 18 | unknown | 6 eligible reserve estimates |
| Jupiter Price V3 | 3 / 3 | 170 / 171 | 3 / 18 | unknown | not used |
| Coinbase Exchange L1 | 9 / 9 | 108 / 431 | 9 / 9 | 9 | 9 two-sided |
| Kraken public depth | 9 / 9 | 230 / 559 | 9 / 9 | 9 | 9 two-sided |

The combined row times only the primary request. Its depth count additionally requires same-pool and price checks. Standalone batch rows count positive fields before joining the primary quote. Their numbers are not additive. Liquid-market freshness requires a book or both side timestamps within 15 seconds. Best sizes do not guarantee a fill. This short check cannot estimate uptime or fill rates. No quote-age, venue, depth, latency or portfolio restrictions were loosened.

## Source decision

- Keep [PumpData](https://pumpdata.fun/pump-fun-api) discovery and timestamped primary prices, [DEX Screener](https://docs.dexscreener.com/api/reference) batch lookup and [GeckoTerminal](https://api.geckoterminal.com/docs/index.html) timestamped fallback. Specific public JSON quotas are uncertain. PumpData separately lists 300 free lookup requests per day on its free route, then paid options. Those allowances cannot be assumed to cover every endpoint. No payment retries.
- [Jupiter](https://developers.jup.ag/docs/price) offers [free access](https://developers.jup.ag/pricing). Its aggregate price lacks a suitable pool-specific last-swap time. [PumpPortal](https://pumpportal.fun/data-api/real-time/) meters token trades at 0.01 SOL per 10,000 events. This adds funding requirements and cannot guarantee available exit depth. Neither is an execution source.
- Use [Coinbase public books](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-book) for the independent liquid experiment and [daily candles](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles) for private historical research. [Kraken](https://docs.kraken.com/api-reference/market-data/get-order-book) is an independent diagnostic. Do not mix venues to fill gaps. Never redistribute vendor snapshots. Check [market data terms](https://www.coinbase.com/legal/market_data) for your use.
- [Alpaca Basic](https://docs.alpaca.markets/docs/about-market-data-api) offers free registered access with IEX-only live equities and limits on recent historical coverage. No authorized key or independently verified adjusted security history was available. Stocks and ETFs remain development-only imports.

## Study outcome

The loader obtained 1,461 complete daily sessions for each of BTC-USD, ETH-USD and SOL-USD. It used 1,096 sessions per symbol for development. All six plans were registered before any final test. Five failed forward checks. Only the ETH seven-session reversal qualified for the final 365 sessions. It failed the cost and statistical requirements. **Six rejected, zero approved, zero active new portfolios.** No BTC or SOL holdout was opened by the evaluator. The original paper portfolios remain unchanged.

Private manifests, prices, performance statistics and the immutable application-level decision log stay in the operator's workspace. A second run on the same registry does not re-test the holdout. Reproduction on another machine is a repeat of this study and cannot count as independent new evidence.
