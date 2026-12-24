# Do popular crypto trading setups work? 40 tested

RSI below 30, golden cross, MACD crossover, big daily moves and 30-day highs and lows, counted on BTC, ETH, SOL, XRP and DOGE futures. Each result shows how often price was higher 24 hours later, **next to how often it is higher anyway**.

**32 of the 40 showed no clear difference from normal.** The most consistent exception was a fall of 10% or more in 24 hours.

## Results

Each cell is: times higher / cases = rate after the setup vs normal rate. **Bold** = clearly different under the rule below.

| Setup | Chart | BTC | ETH | SOL | XRP | DOGE |
|---|---|---|---|---|---|---|
| RSI(14) drops below 30 | 4h | 104/185 = 56% vs 52% | 86/173 = 50% vs 52% | 82/152 = 54% vs 49% | **97/171 = 57% vs 49%** | 98/177 = 55% vs 49% |
| RSI(14) rises above 70 | 4h | 127/233 = 55% vs 52% | 121/225 = 54% vs 52% | 104/195 = 53% vs 49% | 84/182 = 46% vs 49% | 68/156 = 44% vs 49% |
| Falls 10%+ in 24h | 4h | **30/41 = 73% vs 52%** | 44/73 = 60% vs 52% | **81/125 = 65% vs 49%** | **61/91 = 67% vs 49%** | **74/112 = 66% vs 49%** |
| Rises 10%+ in 24h | 4h | 23/43 = 53% vs 52% | 51/97 = 53% vs 52% | 104/196 = 53% vs 49% | 51/122 = 42% vs 49% | 61/149 = 41% vs 49% |
| New 30-day high | 4h | 116/238 = 49% vs 52% | 114/233 = 49% vs 52% | **101/175 = 58% vs 49%** | 62/122 = 51% vs 49% | 51/104 = 49% vs 49% |
| New 30-day low | 4h | 80/140 = 57% vs 52% | 70/132 = 53% vs 52% | 64/137 = 47% vs 49% | 84/148 = 57% vs 49% | **88/147 = 60% vs 49%** |
| Golden cross (50/200) | 4h | 23/46 = 50% vs 52% | 21/38 = 55% vs 52% | **12/38 = 32% vs 49%** | 19/48 = 40% vs 49% | 16/40 = 40% vs 49% |
| MACD bullish crossover | 4h | 294/574 = 51% vs 52% | 275/547 = 50% vs 52% | 243/492 = 49% vs 49% | 265/559 = 47% vs 49% | 255/517 = 49% vs 49% |

These are the main settings, 24 hours later, history up to 2026-12-24. All 360 measurements (three chart sizes, three holding times) are in [`data/setups.csv`](data/setups.csv) and [`data/setups.json`](data/setups.json).

## Check a result yourself

Python 3.9+, nothing to install, no API key:

```bash
python check.py BTC rsi_below
python check.py ETH drop_24h --level 10 --tf 4h --hours 72
```

The script downloads candles from Binance's public futures API. Results can move by a few cases as new candles arrive.

## Method

- A case starts on the candle whose close makes the condition true when the previous candle did not. Entry is the next candle's open.
- Overlapping cases are skipped, so one long sell-off is not counted many times.
- "Normal" is every candle in the same history, measured the same way.
- "Clearly different" needs at least 30 cases, a normal rate outside the 95% interval, and the same direction in both halves of the history.

## Limits

- Testing many setups produces some lucky-looking results. Do not treat every bold cell as an edge.
- Higher more often does not mean profitable. After Bitcoin's 4h RSI fell below 30, price was higher 56% of the time, but the average result after fees was -0.18%.
- Big falls are rare on Bitcoin: 41 cases, only 5 of them in the later half.
- The 10% moves use the 4h chart as their main setting because the 1h chart had too few Bitcoin cases. That choice was made after seeing the counts.
- Funding and slippage are not included. This is not financial advice.

## Who made this

Built by [Signalview](https://www.signalview.xyz), a trading-signal product. Readable pages for each setup: [signalview.xyz/evidence](https://www.signalview.xyz/evidence). Found a mistake? Open an issue.

Code: MIT. Data: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
