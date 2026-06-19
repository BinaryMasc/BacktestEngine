"""
Scalp Strategy 1: Simple Momentum Breakout
- Enters long when price breaks above recent N-candle high
- Enters short when price breaks below recent N-candle low
- Quick take-profit at 1.5x the avg candle range
- Tight stop-loss at 1.0x avg candle range
- Uses fixed fractional position sizing
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.lookback = 12          # candles for high/low range
        self.tp_mult = 1.8          # profit target as multiple of avg range
        self.sl_mult = 1.2          # stop-loss as multiple of avg range
        self.cooldown = 3           # candles to wait after closing
        self.position_risk = 0.02   # risk 2% of balance per trade

        self.history = deque(maxlen=self.lookback)
        self.highs = deque(maxlen=self.lookback)
        self.lows = deque(maxlen=self.lookback)
        self.ranges = deque(maxlen=100)
        self.cooldown_counter = 0
        self.entry_price = 0

    def avg_range(self):
        if len(self.ranges) == 0:
            return 150  # fallback for BTC M5
        return sum(self.ranges) / len(self.ranges)

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']
        candle_range = high - low

        self.history.append(close)
        self.highs.append(high)
        self.lows.append(low)
        self.ranges.append(candle_range)

        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        if self.broker.has_open_position():
            pos = self.broker.position
            pnl_pct = (close - self.entry_price) / self.entry_price
            if pos.side == 'short':
                pnl_pct = -pnl_pct

            # Dynamic take-profit: tp_mult * avg range
            tp_pct = self.tp_mult * self.avg_range() / close
            sl_pct = self.sl_mult * self.avg_range() / close

            if pnl_pct >= tp_pct or pnl_pct <= -sl_pct:
                self.broker.close_position()
                self.cooldown_counter = self.cooldown
            return

        # Need enough data
        if len(self.history) < self.lookback or self.cooldown_counter > 0:
            return

        # Compute breakout levels
        recent_high = max(self.highs)
        recent_low = min(self.lows)
        avg_range_val = self.avg_range()

        # Position size: risk-based
        size = (self.broker.current_balance * self.position_risk) / avg_range_val

        # Breakout signals
        if close > recent_high:
            self.entry_price = close
            self.broker.buy(size=size)

        elif close < recent_low:
            self.entry_price = close
            self.broker.sell(size=size)
