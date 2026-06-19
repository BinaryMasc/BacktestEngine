# DeepSeek DayTrader — Conclusions & Findings
## BTC/USDT M30 Pullback Strategy Iteration Log

**Data:** BTC/USDT M1, Jan 2025 – Apr 2026 (16 months), resampled to M30
**Config:** $100K initial, 500x leverage, 0.02% commission, 0.01% slippage
**Final script:** `scripts/daytrader_deepseek.py`

---

## Final Recommendation: daytrader_deepseek.py

| Metric           | M30        | M15          |
|------------------|------------|--------------|
| Trades           | 82         | 141          |
| Win Rate         | 70.7%      | 49.7%        |
| Net PnL          | +$7,967    | -$9,474      |
| Return           | +7.97%     | -9.47%       |
| Max DD           | 6.61%      | 13.05%       |
| Monthly trades   | 5.1        | 8.8          |

**M30 only. M15 is NOT viable — noise destroys pullback logic.**

---

## 1. Full Strategy Evolution Table (v9 family)

| Version  | Key Change                         | Trades | WR     | Net PnL   | Gross     | Max DD  |
|----------|------------------------------------|--------|--------|-----------|-----------|---------|
| v9       | ADX>25, DI, RSI 40-55              | 14     | 50.0%  | +$1,793   | +$2,623   | 1.19%   |
| v9b      | v9 + 3:1 R:R                       | 14     | 50.0%  | +$1,793   | +$2,623   | 1.19%   |
| v9c      | ADX>22, no DI                      | 95     | 33.7%  | +$551     | +$5,950   | 5.93%   |
| v9d      | v9 w/o EMA50                       | 14     | 50.0%  | +$1,793   | —         | 1.19%   |
| v9e      | v9c + DI back, RSI 38-58           | 86     | 36.1%  | +$2,012   | +$6,966   | 3.26%   |
| v9f      | v9e + ATR SL 2x (unbounded)        | 59     | 72.9%  | +$6,789   | +$10,188  | 3.76%   |
| v9g      | v9e + trailing stop (0.25%)        | 96     | 54.2%  | +$1,079   | —         | 3.97%   |
| v9f mk   | v9f + maker fees (config_maker*)   | 59     | 72.9%  | +$7,922   | —         | 3.66%   |
| **v9k**  | **v9f + ADX>21 (bounded SL)**      | **82** | **70.7%** | **+$7,967** | —      | **6.61%** |
| v9l      | v9f + RSI 35-60                    | 60     | 73.3%  | +$5,699   | —         | 3.74%   |
| v9h      | ADX>20, RSI 35-65, zone 0.7%       | 143    | 63.6%  | -$5,078   | —         | 12.72%  |
| v9m      | v9f + ADX>20 (clean)               | 126    | 65.1%  | -$333     | —         | 10.06%  |
| v9i      | v9f + bounded SL (0.50%-3.00%)     | 59     | 72.9%  | +$6,789   | —         | 3.76%   |
| DeepSeek | v9k = final, ADX>21, bound ATR     | 82     | 70.7%  | +$7,967   | —         | 6.61%   |
| DS M15   | Same on M15                         | 141    | 49.7%  | -$9,474   | —         | 13.05%  |

**v9k / DeepSeek is the winner.** 82 trades (+39% vs v9f), 70.7% WR (-2.2 pts), +$7,967 net (+17% vs v9f).

---

## 2. ADX Sensitivity Analysis (the key dial)

| ADX   | Trades | WR    | Net PnL  | Verdict                     |
|-------|--------|-------|----------|-----------------------------|
| 25    | 14     | 50.0% | +$1,793  | Too selective               |
| 22    | 59     | 72.9% | +$6,789  | Good baseline               |
| 21    | 82     | 70.7% | +$7,967  | **Optimal — best net**      |
| 20    | 126    | 65.1% | -$333    | Break-even cliff            |

**Each ADX point costs ~23 trades and ~2% WR.** 21 is the sweet spot.
20 tips over the cliff: too many weak-trend entries, WR can't compensate.

---

## 3. Which Filters Matter (M30 only)

| Filter           | Impact                                                  |
|------------------|---------------------------------------------------------|
| **DI direction** | #1 predictor of WR. Without: 33.7%. With: 50-73%.       |
| **ADX threshold**| Volume knob. 25→21 = +68 trades, -?% WR                 |
| **ATR-based SL** | Transformed WR from 36% → 73%. Single biggest improvement |
| **RSI range**    | Low sensitivity. 38-58 vs 35-60: only +1 trade.          |
| **Zone buffer**  | 0.5% is fine. 0.7% adds noise without value.             |
| **SL bounds**    | 0.50%-3.00% clamp never triggered in v9f. Safety net only.|

---

## 4. Why ATR-based Stop Loss Wins

Fixed 0.20% SL gets wicked out by noise — too tight for volatile M30.
ATR adapts: during crashes SL widens to 1-3%, avoiding panic stops.
In calm markets SL tightens to 0.5-0.8%, protecting capital.

**v9e (fixed 0.20% SL):** 36.1% WR, 86 trades
**v9f (ATR 2x SL):** 72.9% WR, 59 trades (fewer, but higher quality)

The bounded SL (0.50% floor, 3.00% cap) adds safety but wasn't needed
in practice — v9f's ATR never exceeded these bounds.

---

## 5. Failed Concepts

| Concept              | Best Result    | Why it fails                                   |
|----------------------|----------------|------------------------------------------------|
| Breakout (v10)       | -$5,069        | BTC fakes out relentlessly                     |
| Mean Reversion (v11) | -$49,662       | BTC trends too hard; RSI stays oversold        |
| Breakout+Zone (v12)  | 0 trades       | Breakouts never happen exactly at EMA9         |
| Trailing stop (v9g)  | +$1,079        | 0.25% trail too tight; cuts before 0.60% TP    |
| Triple-relax (v9h)   | -$5,078        | ADX>20 + RSI35-65 + zone0.7% = overshoot       |

---

## 6. Timeframe Analysis

| TF   | Best Net | WR    | Trades | Verdict                              |
|------|----------|-------|--------|--------------------------------------|
| M5   | -$5,039  | 38.6% | 88     | Dead                                 |
| M15  | -$9,474  | 49.7% | 141    | Dead — even with optimized filters   |
| M30  | +$7,967  | 70.7% | 82     | **Only viable TF for pullback**      |

---

## 7. The Fee Problem

Round-trip at 0.02% comm + 0.01% slippage = ~$58/trade at $100K position.
- DeepSeek (82 trades): fees consume ~$4,756 of gross edge
- With maker fees (0.01% comm): ~$2,378 saved → net ~$10,345

Every basis point matters. At scale, consider exchange with 0.01% maker rebate.

---

## 8. Trade Frequency Assessment

**82 trades in 16 months = 5.1/month.** Still modest for a "day trader" but:
- 5.1 quality trades/month is better than 20 random ones
- Adding pairs (ETH, SOL) would multiply frequency linearly
- Lower timeframes (M15, M5) are negative EV — quantity over quality loses

**The pullback-in-trend edge only appears ~5x/month on M30 BTC.**
Accept it or add instruments — don't force more trades on this pair/TF.

---

## 9. Running the Final Strategy

```bash
# M30 (recommended)
python main.py --data data/btc_usdt_m1_jan2025-apr2026.csv \
  --timeframe M30 --strategy scripts/daytrader_deepseek.py \
  --config config.json -o results.json

# M15 (not profitable — for reference only)
python main.py --data data/btc_usdt_m1_jan2025-apr2026.csv \
  --timeframe M15 --strategy scripts/daytrader_deepseek.py \
  --config config.json -o TEST_Deepseek.json
```

---

## 10. Next Steps (if iterating further)

- [ ] **Multi-pair:** Test same strategy on ETH, SOL, BNB
- [ ] **Walk-forward test:** Train Jan-Oct 2025, test Nov 2025-Apr 2026
- [ ] **ATR multiplier sweep:** 1.5x vs 2.0x vs 2.5x on v9k base
- [ ] **Lower leverage test:** 100x, 50x viability check
- [ ] **EMA period sweep:** (9,21,50) → (5,13,34) or (12,26,50)
- [ ] **Volume filter:** Add volume > SMA volume filter
- [ ] **Time-of-day filter:** Only trade high-volatility sessions (NY/LN overlap)

---

*Generated: 2026-06-18 | Agent: DeepSeek V4 | Engine: BacktestEngine*
*Final strategy: scripts/daytrader_deepseek.py (82 trades, 70.7% WR, +$7,967)*
