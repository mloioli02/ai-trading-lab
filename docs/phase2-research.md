# Phase 2 research and integration decisions

Reviewed December 16, 2026. The three GitHub projects were inspected at the revisions below. No external project was installed or run. The lab still uses the Python standard library and its own SQLite database.

## Architecture fit

| Project and revision | Where it fits | Decision |
| --- | --- | --- |
| [GMGN Skills](https://github.com/GMGNAI/gmgn-skills/tree/a7aa99cc826962d833114aaa4a109772a9f070e6) | MIT, Node 18+ CLI and agent skills. Trenches can filter Pump.fun launches. Token and holder analytics cover developer and bundler labels. | Potential future read-only enrichment behind a separate importer. The public key is for testing. Normal read access requires a personal API key. A reliable current price and quota for this OpenAPI were not established. No CLI, credentials, signing, wallet or swap code is included. Its bundled **volume** metric cannot establish bundled **supply**. |
| [TradeMemory Protocol](https://github.com/mnemox-ai/tradememory-protocol/tree/cb599bd3614560435670a7afaee44d1bb62ec507) | MIT, Python 3.10+, local SQLite memory, MCP tools, outcome-weighted recall and audit facilities. Best fit for post-run analysis. | A future exporter can pair completed entries and exits by run, strategy and mint, carrying net costs, decision time and time the outcome became known. Keep its database separate. Its recall and scoring would change the experiment, so the simulator retains its deterministic counts. No broker proxy or sync is needed. |
| [Vibe-Trading](https://github.com/HKUDS/Vibe-Trading/tree/be0b852c7ca62be04b031d64638d33c62468c3e0) | MIT, Python 3.11–3.14 for the reviewed package. Paper and shadow portfolios, volume caps, backtesting, reports and agent tools. | Useful for independent comparisons with exported results. Its own account lifecycle, data feeds, model configuration and costs would introduce additional variables. Keep it outside the execution path. Pool liquidity here and its bar volume limits measure different things. |

The boundary is a timestamped single-mint CSV. The optional data collector knows nothing about accounts. Strategies cannot initiate requests or submit trades. The engine applies identical controls to both comparison accounts.

## Data-source assessment

| Source | Access, price and limits at review | Fields and limitations |
| --- | --- | --- |
| [PumpData event feed](https://pumpdata.fun/pump-fun-api) | Free HTTPS GET without a key. `/events/since.json?kinds=create` covers a rolling hour, initially roughly ten minutes. Follow `next_since` when `more` is true. One live page returned 500 records. A numeric request quota for this feed was not published in the reviewed reference. | Creation time, case-sensitive mint, deployer, developer purchases and sales, early buying and current market cap. Best fit for bounded launch discovery. This third-party index can lag or miss events. It offers no verified completeness guarantee. |
| [PumpData quote and screener](https://pumpdata.fun/pump-fun-api) | Free single-mint `/now/{mint}.json` returns limited fields without a key. `/screener.json` offers a recently cached screen without a key. No numeric limit for these specific keyless reads was verified. The lab waits at least 60 seconds between samples within a job, with up to 60 attempts. | USD price, last trade, venue, market cap and supply basis. An exact match on the filtered screen can supply the top-ten share. Most tokens will have no such match. Additional keyed analytics are unused. |
| [DEX Screener](https://docs.dexscreener.com/api/reference) | Public GET `/token-pairs/v1/solana/{mint}`, 300 requests/minute. No key, payment or signup was required in the live check. | Pool address, venue, assets, price, liquidity where reported, transactions, volume, FDV, market cap and pool creation time. Used only for matching pool liquidity. Pair creation can occur after launch. A price alone cannot establish depth. |
| [PumpPortal](https://pumpportal.fun/data-api/real-time/) | [Creation and migration are free](https://pumpportal.fun/fees/). Token and account trade streams cost 0.01 SOL per 10,000 events and require a key linked to a wallet funded with at least 0.02 SOL. [WebSocket guidance](https://pumpportal.fun/FAQ/) specifies one connection, at most 200 subscription messages/s and 5,000 addresses/message. | Alternative for lower-latency discovery at processed commitment. It requires a separate stream handler and does not by itself supply all quote and risk fields. No connection was made. |
| [GMGN OpenAPI](https://github.com/GMGNAI/gmgn-skills#readme) | Personal credentials for regular use. Public test access does not establish a permanent free entitlement. | Potentially useful holder and wallet classifications. Historical availability, attribution methodology and stable entitlements need verification before use. |

PumpData also documents a **different** `/free` lookup allowance of 30 requests per five minutes and 300 per day per IP, with some paid lookups at $0.005 each. These limits do not describe the specific unkeyed feeds above. The collector never requests a paid path, negotiates payments, follows redirects or retries HTTP 402/429. Avoid concurrent polling jobs. A local sample interval is not a provider guarantee.

## What the observations mean

- **Age** is elapsed whole seconds since the provider's launch timestamp at local UTC receipt. Developer activity is the snapshot known at `launch_as_of`. It is not refreshed by subsequent price samples. The deployer is the transaction payer and may differ from a project creator.
- **Market capitalization** uses the provider's USD field only with a reported launch or on-chain supply basis. Launch supply can be outdated after burns. The adapter drops default-supply estimates, never substitutes FDV and never derives a price from a cap.
- **Liquidity** requires exactly one same-venue Solana pool for the base mint against wrapped SOL, with a quoted USD price within 10% of the primary source. This tolerance is a lab assumption. The cross-check cannot synchronize provider caches. Liquidity can be absent on a bonding curve. Total pool value is an imperfect proxy for executable depth.
- **Concentration** is the provider's top-ten share on a matching screen no more than 120 seconds old. No claim is made about beneficial ownership or pool exclusions. Missing fields stay blank.
- **Bundling** is unresolved. First-ten-second buys can include unrelated traders and repeated turnover. The provider even returned some early-buy ratios above one. Out-of-range values are discarded. The separate `bundled_supply_share` column is reserved for independently verified data. The collector never populates it.
- **Time integrity** requires a positive live price with a last trade within 120 seconds. Repeated or older trade timestamps, future data and stale quotes stop capture. The receipt time is the replay timestamp. A later snapshot is never assigned to launch time. A provider can withdraw its price for a thin pool. The collector stops and keeps the prior file intact. Review gaps before replaying or combining sessions.

## Validation and limits

The [offline fixture](../tests/fixtures/pump_excerpt.json) contains selected fields from public responses on December 16, 2026. The event, quote, screener and pair responses were collected separately. They do not constitute a time series. One observed pair disagreed with the primary price by more than 10%, so its depth was intentionally unavailable. Another live token produced two usable samples before the source withheld its price for a thin pool. No substitute price was recorded.

This is a forward collection tool. It cannot reconstruct launch-time holders, wallet activity or historical order books retroactively. To avoid survivorship bias, keep original launch pages and record missing or unpriced tokens when evaluating a cohort. Small samples and selective availability cannot establish profitability.
