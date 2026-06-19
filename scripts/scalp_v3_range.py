"""
Scalp Strategy v3b: Range Scalper with Fixed Sizing
- Identifies tight consolidation zones via low ATR ratio
- Buys at range support, sells at range resistance
- Fixed position size (1-2 BTC) to manage commission drag
- Wide TP (0.25%) vs tight SL (0.1%)
- Only trades in low-volatility regimes where ranges hold
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        # Range detection
        self.range_lookback = 20
        self.atr_short = 14
        self.atr_long = 50
        
        # Range must be: max_range_pct of price, and atr_ratio < max_atr_ratio
        self.max_range_pct = 0.005     # range height < 0.5%
        self.min_range_pct = 0.0008    # range height > 0.08%
        self.max_atr_ratio = 0.85      # short ATR must be < 85% of long ATR (contracting vol)

        # Trade params
        self.fixed_size = 1.5          # BTC
        self.tp_pct = 0.0025           # 0.25%
        self.sl_pct = 0.0010           # 0.10%
        self.cooldown = 4
        self.range_stability = 6       # candles range must stay contained

        # State
        self.highs = deque(maxlen=self.range_lookback)
        self.lows = deque(maxlen=self.range_lookback)
        self.closes = deque(maxlen=self.range_lookback)
        self.tr_short = deque(maxlen=self.atr_short)
        self.tr_long = deque(maxlen=self.atr_long)
        
        self.cooldown_counter = 0
        self.entry_price = 0
        self.in_range = False
        self.range_high = 0
        self.range_low = 0
        self.range_ticks = 0

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']

        self.highs.append(high)
        self.lows.append(low)

        # True range
        if len(self.closes) > 0:
            prev_close = self.closes[-1]
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        else:
            tr = high - low
        self.tr_short.append(tr)
        self.tr_long.append(tr)
        self.closes.append(close)

        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        # ---- Manage open position ----
        if self.broker.has_open_position():
            pos = self.broker.position
            pnl_pct = (close - self.entry_price) / self.entry_price
            if pos.side == 'short':
                pnl_pct = -pnl_pct

            if pnl_pct >= self.tp_pct or pnl_pct <= -self.sl_pct:
                self.broker.close_position()
                self.cooldown_counter = self.cooldown
            return

        if self.cooldown_counter > 0:
            return

        if len(self.tr_short) < self.atr_short or len(self.tr_long) < self.atr_long:
            return

        atr_s = sum(self.tr_short) / len(self.tr_short)
        atr_l = sum(self.tr_long) / len(self.tr_long)

        # Compute current range
        r_high = max(self.highs)
        r_low = min(self.lows)
        r_height = r_high - r_low
        r_pct = r_height / close

        # Range detection: tight range + contracting volatility
        valid_range = (
            self.min_range_pct <= r_pct <= self.max_range_pct
            and atr_s < atr_l * self.max_atr_ratio
        )

        if valid_range and not self.in_range:
            # Confirm range stability
            mid = (r_high + r_low) / 2
            recent = list(self.closes)[-self.range_stability:]
            contained = all(r_low * 0.997 <= c <= r_high * 1.003 for c in recent)
            if contained:
                self.in_range = True
                self.range_high = r_high
                self.range_low = r_low
                self.range_ticks = 0

        if not self.in_range:
            return

        # Update range boundaries (allow small expansion)
        self.range_high = max(self.range_high, r_high)
        self.range_low = min(self.range_low, r_low)
        self.range_ticks += 1

        # Exit range if it expands too much or stays too long
        r_height = self.range_high - self.range_low
        if r_height / close > self.max_range_pct * 1.5 or self.range_ticks > 60:
            self.in_range = False
            return

        # Trade at range extremes
        dist_from_low = (close - self.range_low) / max(r_height, 1)
        dist_from_high = (self.range_high - close) / max(r_height, 1)

        # Long: bottom 25% of range
        if dist_from_low < 0.25 and close > self.range_low:
            self.entry_price = close
            self.broker.buy(size=self.fixed_size)

        # Short: top 25% of range
        elif dist_from_high < 0.25 and close < self.range_high:
            self.entry_price = close
            self.broker.sell(size=self.fixed_size)
