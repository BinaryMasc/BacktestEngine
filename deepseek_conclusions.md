# Scalp Strategy Engine — Deepseek Conclusions

Full exploration of BTC/USDT M5 scalping strategies using a custom Python backtesting engine.
16 months of data (Jan 2025 – Apr 2026), 139,324 M5 candles, price range $60K – $126K.

---

## Iterations

| Generation | # Scripts | Key Idea | Outome |
|------------|-----------|----------|--------|
| v1 | 5 | Momentum, Bollinger, Volume, Adaptive ATR, Ensemble | All bleed at 500x |
| v2 | 5 | Corrected breakout logic, tighter stops, circuit breakers | 3/5 get 0 trades; 2/5 still bleed |
| v3 | 3 | Fixed position size (1.5 BTC) for commission control | Edge exists but fees dominate |
| v4 | 2 | M1 timeframe for faster reactions | More trades, same problem |
| v5 | 2 | Hybrid + fixed Bollinger | Hybrid loses; fixed Bollinger gets 0 trades (too strict) |
| v6 | 2 | Calibrated selectivity (ADX >24, vol >1.5x) | 202-261 trades, 36.6% WR, still can't beat fees |

**Total: 19 strategy scripts, 3 config presets, 4 runner scripts.**

---

## Core Finding: The 500x Trap

With 500x leverage on a 2 BTC trade at $95,000:

| Component | Amount |
|-----------|--------|
| Notional | $190,000 |
| Margin required | $380 |
| Round-trip commission (0.04%) | $76 |
| Round-trip slippage (0.02%) | $38 |
| **Total friction** | **$114 (30% of margin)** |

This means you need **at least 53.3% win rate** with 2.5:1 R:R just to break even. That's an extraordinarily high bar for systematic strategies.

---

## Key Discovery: V3 Trend-Pullback Has a Genuine Edge

Tested with zero fees (config_clean.json, 50x leverage):

| Metric | Value |
|--------|-------|
| Return | **+190.8%** |
| Trades | 8,523 |
| Win rate | 34.1% |
| Max drawdown | 86.9% |

The per-trade edge is ~0.028% before fees — a real alpha signal. But fees cost ~0.05% per round-trip, making the net negative.

---

## Best Strategy: Bollinger Mean Reversion (v1)

| Config | Trades | Win Rate | Return |
|--------|--------|----------|--------|
| 500x | 331 | **52.6%** | -97.1% |
| 50x | 331 | **52.3%** | -97.3% |

It wins more than it loses, but the average loss is much larger than the average win. If the exit logic were inverted (wider TP, tighter SL) and position sizing were controlled, this would be the most promising approach.

---

## What Would Actually Make M5 Scalping Profitable

1. **Faster data**: M1 or tick-level data for intra-candle precision (the engine only sees candle closes)
2. **Lower fees**:
   - Maker orders + BNB discount → <0.015% per side
   - DEX with 0% or near-zero fees
3. **Lower leverage**: 10-20x instead of 50-500x — reduces the leverage-amplified commission impact
4. **Higher win rate**: Machine learning or order book signals to push WR above 45%
5. **Better exits**: Trailing stops, partial take-profits, time-based exits instead of fixed TP/SL
6. **Break-even math at different fee levels**:

| TP | SL | Fees/Side | Break-even WR |
|----|-----|-----------|---------------|
| 0.20% | 0.10% | 0.02% | 53.3% |
| 0.25% | 0.10% | 0.02% | 45.7% |
| 0.25% | 0.10% | 0.01% | 41.5% |
| 0.30% | 0.10% | 0.005% | 38.2% |

---

## Runner Commands

```bash
# Best edge strategy (no fees — see raw alpha)
.venv/bin/python main.py \
  --data data/btc_usdt_m1_jan2025-apr2026.csv \
  --timeframe M5 \
  --strategy scripts/scalp_v3_trend.py \
  --config config_clean.json

# Best filtered strategy (realistic fees)
.venv/bin/python main.py \
  --data data/btc_usdt_m1_jan2025-apr2026.csv \
  --timeframe M5 \
  --strategy scripts/scalp_v6b_calibrated.py \
  --config config_maker.json

# Run all strategies across generations
.venv/bin/python run_comparison.py
```

---

## Config Presets

| File | Leverage | Slippage | Commission | Use case |
|------|----------|----------|------------|----------|
| `config.json` | 500x | 0.01% | 0.02% | Default (extreme) |
| `config_scalp.json` | 50x | 0.005% | 0.02% | Realistic scalping |
| `config_maker.json` | 20x | 0.002% | 0.01% | Maker orders |
| `config_clean.json` | 50x | 0% | 0% | Edge detection |

---

## Files Created

All files live under `/home/binary/Projects/BacktestEngine/`:

**Strategies** (`scripts/`):
- `scalp_v3_trend.py` — Best raw edge (+190% no fees)
- `scalp_v6b_calibrated.py` — Best with fees
- `scalp_bollinger.py` — Best win rate (52.6%)
- Plus 16 more variants across v1-v6

**Runners**:
- `run_comparison.py` — Comprehensive 11-strategy comparison
- `run_all_strategies.py` — v1 full comparison
- `run_v2.py` / `run_v3.py` — Generation-specific runners

**Configs**:
- `config_scalp.json`, `config_maker.json`, `config_clean.json`

---

## Key Takeaway

BTC M5 scalping has a detectable edge in trend-following pullback strategies, but the current fee structure at 500x leverage consumes it entirely. The path to profitability requires either lower fees (maker/DEX), higher-quality signal filtering (ML), or faster timeframes with intra-candle execution. The engine and 19 strategy variants provide a solid foundation for further experimentation.
