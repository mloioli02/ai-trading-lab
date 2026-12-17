# Binance hourly historical evaluation

Only historical estimates. All trial returns are net of modeled costs. No real trades.

## Reference audit

Baseline USD-stablecoin reference. The fully invested comparison is hypothetical and ignores capacity. The registered simulation can miss a purchase and remain in cash. Specifically the opening SOL order failed in 2023, also affecting the equal-weight path. Exposure matching scales those simulated full-size paths after the fact. A smaller order might have filled. Do not infer superiority from that mismatch.

|Market|Year|Full hold after modeled fees and impact|Capacity-limited hold|Blocked trend orders|
|---|---|---:|---:|---:|
|BTCUSDT|2023|154.78%|154.78%|0|
|BTCUSDT|2024|119.35%|119.35%|0|
|BTCUSDT|2025|-7.38%|-7.38%|0|
|ETHUSDT|2023|89.85%|89.85%|0|
|ETHUSDT|2024|45.00%|45.00%|0|
|ETHUSDT|2025|-11.79%|-11.79%|0|
|SOLUSDT|2023|902.89%|0.00%|23|
|SOLUSDT|2024|86.83%|86.83%|0|
|SOLUSDT|2025|-35.37%|-35.37%|0|
## Rules · 92 trials
Seal `211218b76ae81e87378ae9f64e56b57d9f5bf8ad1393a93bc1e528162fb3cdce` · commit `821a99857070159babb6a7b071daff72c1f338a1` · CSCV below-median frequency 10.0%.

Median compound returns by family and symbol, in percent. Trend and hold attempt full exposure subject to capacity. Matched references scale to average exposure. Equal means equal-weight BTC, ETH and SOL.

|Family|Symbol|N|Base|2×|Delay|4×|Cash|Hold|Trend|Matched hold|Matched trend|
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|A|BTCUSDT|6|-15.86|-23.82|-15.31|-37.43|0.00|417.61|124.30|10.15|4.18|
|A|ETHUSDT|6|-12.22|-19.26|-12.53|-30.55|0.00|142.83|106.55|4.00|2.67|
|A|SOLUSDT|6|-1.85|-6.95|-1.04|-16.20|0.00|20.75|535.06|1.17|11.19|
|B|BTCUSDT|12|-3.25|-5.77|-3.84|-10.89|0.00|417.61|124.30|2.38|0.97|
|B|ETHUSDT|12|-4.29|-6.80|-4.20|-11.48|0.00|142.83|106.55|1.02|0.71|
|B|SOLUSDT|12|3.16|0.34|2.15|-5.10|0.00|20.75|535.06|0.46|4.18|
|C|BTCUSDT|12|-4.17|-6.75|-4.36|-11.40|0.00|417.61|124.30|1.61|0.73|
|C|ETHUSDT|12|-5.20|-7.43|-4.26|-11.68|0.00|142.83|106.55|0.67|0.36|
|C|SOLUSDT|12|-0.63|-2.26|-0.42|-5.28|0.00|20.75|535.06|0.15|1.96|
|D|equal|2|-4.17|-7.86|-4.34|-14.77|0.00|172.90|303.99|3.96|5.93|

Nonexclusive failure counts

- multiplicity · 92
- nonpositive expectancy or cost stress · 89
- matched benchmark · 86
- period instability · 84
- stranded · 9

Outer-year median net returns across configurations

- 2023 · -0.86%
- 2024 · -1.38%
- 2025 · -1.60%

Conditional P&L per closed trade in USDT, pooled descriptively across trials. The observations overlap. These averages cannot be traded as a portfolio.

- bull · -0.0074 over 26798 trial exits
- bear · -0.0292 over 8454 trial exits
- low · -0.0148 over 13711 trial exits
- mid · -0.0154 over 13204 trial exits
- high · -0.0047 over 8337 trial exits
- broad-up · -0.0092 over 26906 trial exits
- broad-down · -0.0238 over 8346 trial exits

## Models · 66 trials
Seal `ea61d60e057f3176cf4937130869a272635261183d2b7a0516d3358eabbc0a69` · commit `4619342c32b21467354687c79565598aefbbce74` · CSCV below-median frequency 22.9%.

Median compound returns by family and symbol, in percent. Trend and hold attempt full exposure subject to capacity. Matched references scale to average exposure. Equal means equal-weight BTC, ETH and SOL.

|Family|Symbol|N|Base|2×|Delay|4×|Cash|Hold|Trend|Matched hold|Matched trend|
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|H|BTCUSDT|16|0.25|-0.01|0.06|-0.58|0.00|417.61|124.30|-0.01|-0.03|
|H|ETHUSDT|16|-0.97|-2.34|-0.43|-4.02|0.00|142.83|106.55|-0.09|0.45|
|H|SOLUSDT|16|1.20|0.80|1.87|0.20|0.00|20.75|535.06|-0.15|0.02|
|L|BTCUSDT|6|-0.71|-1.48|-0.21|-3.01|0.00|417.61|124.30|0.05|-0.09|
|L|ETHUSDT|6|-0.84|-1.94|-1.79|-4.10|0.00|142.83|106.55|-0.09|0.49|
|L|SOLUSDT|6|0.66|0.04|-0.18|-1.22|0.00|20.75|535.06|-0.22|0.02|

Nonexclusive failure counts

- multiplicity · 66
- unstable inner selection · 64
- period instability · 63
- nonpositive expectancy or cost stress · 49
- matched benchmark · 37
- insufficient closes · 30
- no incremental value · 25

Outer-year median net returns across configurations

- 2023 · 0.00%
- 2024 · 0.00%
- 2025 · 0.09%

Conditional P&L per closed trade in USDT, pooled descriptively across trials. The observations overlap. These averages cannot be traded as a portfolio.

- bull · -0.0019 over 1061 trial exits
- bear · 0.0064 over 3031 trial exits
- low · -0.0217 over 131 trial exits
- mid · -0.0141 over 484 trial exits
- high · 0.0078 over 3477 trial exits
- broad-up · 0.0175 over 1114 trial exits
- broad-down · -0.0007 over 2978 trial exits

## Calibration

Equal-weight averages over outer fits. EV is in basis points per opportunity. Realized targets include skipped opportunities and are not executed P&L.

|Model|Horizon|Brier|Log loss|ECE|AUC|Forecast EV|Realized EV|Approx SE|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|L|6h|0.2205|0.6331|0.0398|0.5349|-45.65|-28.18|7.73|
|L|24h|0.2487|0.6917|0.0569|0.4960|-52.85|-11.18|32.65|
|H|6h|0.2204|0.6330|0.0385|0.5379|-43.83|-28.18|7.76|
|H|24h|0.2482|0.6902|0.0513|0.4999|-47.90|-11.18|32.76|

### Reliability diagram

Horizontal axis is predicted probability. Points show pooled observed rates, with repeated dependent observations. Private diagnostics contain individual fold bands.

|Probability bin|Mean forecast|Observed|Observed rate|
|---|---:|---:|---|
|0–10%|8.84%|18.03%|▰▰▰▰▰|
|10–20%|17.59%|25.86%|▰▰▰▰▰▰▰▰|
|20–30%|25.20%|29.73%|▰▰▰▰▰▰▰▰▰|
|30–40%|34.87%|39.01%|▰▰▰▰▰▰▰▰▰▰▰▰|
|40–50%|43.82%|42.43%|▰▰▰▰▰▰▰▰▰▰▰▰▰|
|50–60%|52.70%|50.18%|▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰|
|60–70%|63.68%|51.43%|▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰|
|70–80%|73.80%|61.92%|▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰|
|80–90%|83.16%|77.19%|▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰|
|90–100%|95.36%|55.56%|▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰|

## Decision

NO STRATEGY QUALIFIED.

A, B, C and D denote scaled momentum, breakout, conditional reversal and rotation. L and H denote logistic regression and histogram boosting. Registry returns are fractions. Mean confidence limits are daily. Profit factor and ratios with zero denominators are undefined. The data gaps, overlapping training periods, stablecoin quote currency, approximate capacity and lack of historical books limit interpretation.
