"""
Scalp Strategy v4b: M1 Range Mean-Reversion
- Identifies micro-ranges on M1 (0.1-0.3% wide, lasting 15+ candles)
- Scalps range edges: buy at support, sell at resistance
- Exits on range breakout or TP/SL
- Very small 0.5 BTC positions
- 0.15% TP, 0.05% SL
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.range_period = 20
        self.range_min_pct = 0.0008   # 0.08%
        self.range_max_pct = 0.0035   # 0.35%

        self.fixed_size = 0.5         # BTC
        self.tp_pct = 0.0015          # 0.15%
        self.sl_pct = 0.0005          # 0.05%
        self.cooldown = 3

        self.highs = deque(maxlen=self.range_period)
        self.lows = deque(maxlen=self.range_period)
        self.closes = deque(maxlen=self.range_period)

        self.in_range = False
        self.range_high = 0
        self.range_low = 0
        self.range_stable = 0
        self.entry_price = 0
        self.cooldown_counter = 0

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']

        self.highs.append(high)
        self.lows.append(low)
        self.closes.append(close)

        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        # Manage position
        if self.broker.has_open_position():
            pos = self.broker.position
            pnl_pct = (close - self.entry_price) / self.entry_price
            if pos.side == 'short':
                pnl_pct = -pnl_pct

            if pnl_pct >= self.tp_pct or pnl_pct <= -self.sl_pct:
                self.broker.close_position()
                self.cooldown_counter = self.cooldown
            elif self.in_range:
                # Exit if range breaks against position
                if pos.side == 'long' and close < self.range_low * 0.999:
                    self.broker.close_position()
                    self.in_range = False
                elif pos.side == 'short' and close > self.range_high * 1.001:
                    self.broker.close_position()
                    self.in_range = False
            return

        if self.cooldown_counter > 0:
            return

        if len(self.highs) < self.range_period:
            return

        r_high = max(self.highs)
        r_low = min(self.lows)
        r_pct = (r_high - r_low) / close

        # Detect range
        if self.range_min_pct <= r_pct <= self.range_max_pct:
            if not self.in_range:
                # Confirm: most closes within range
                mid = (r_high + r_low) / 2
                recent = list(self.closes)[-8:]
                in_range_count = sum(1 for c in recent if r_low*0.999 <= c <= r_high*1.001)
                if in_range_count >= 7:
                    self.in_range = True
                    self.range_high = r_high
                    self.range_low = r_low
                    self.range_stable = 0
        else:
            self.in_range = False
            return

        if not self.in_range:
            return

        # Track stability
        self.range_stable += 1
        if self.range_stable > 40:
            self.in_range = False  # range too old, reset
            return

        # Slightly expand boundaries
        self.range_high = max(self.range_high, r_high)
        self.range_low = min(self.range_low, r_low)
        r_h = self.range_high - self.range_low
        if r_h / close > self.range_max_pct * 1.5:
            self.in_range = False
            return

        # Trade edges
        dist_low = (close - self.range_low) / max(r_h, 1)
        dist_high = (self.range_high - close) / max(r_h, 1)

        if dist_low < 0.3:
            self.entry_price = close
            self.broker.buy(size=self.fixed_size)
        elif dist_high < 0.3:
            self.entry_price = close
            self.broker.sell(size=self.fixed_size)
