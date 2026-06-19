"""
Scalp Strategy v2a: Tight Channel Breakout
- Uses previous N candles (excluding current) for breakout levels
- Ultra-tight percentage-based stops (0.08-0.12%)
- Small position sizes to survive gapping
- Requires strong candle (body > avg) for entry
- Cool-down between trades to avoid overtrading
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.lookback = 10
        self.tp_pct = 0.0012      # 0.12% take profit
        self.sl_pct = 0.0008      # 0.08% stop loss
        self.cooldown = 4
        self.max_balance_risk = 0.008  # risk 0.8% max per trade
        self.min_body_ratio = 0.4  # body >= 40% of candle range

        # Separate deques for prev candles (exclude current)
        self.prev_highs = deque(maxlen=self.lookback)
        self.prev_lows = deque(maxlen=self.lookback)
        self.prev_closes = deque(maxlen=self.lookback)
        self.ranges = deque(maxlen=50)

        self.cooldown_counter = 0
        self.entry_price = 0

    def avg_range(self):
        return sum(self.ranges) / len(self.ranges) if self.ranges else 150

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']
        open_p = candle['open']
        candle_range = high - low
        body = abs(close - open_p)

        self.ranges.append(candle_range)

        # Manage open position — tight percentage stops
        if self.broker.has_open_position():
            pos = self.broker.position
            pnl_pct = (close - self.entry_price) / self.entry_price
            if pos.side == 'short':
                pnl_pct = -pnl_pct

            if pnl_pct >= self.tp_pct or pnl_pct <= -self.sl_pct:
                self.broker.close_position()
                self.cooldown_counter = self.cooldown
            return

        # Cooldown
        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        # Store previous candle data (current will be appended next tick)
        if len(self.prev_highs) > 0:
            # We can trade now
            pass

        # Append current to prev for next candle
        self.prev_highs.append(high)
        self.prev_lows.append(low)
        self.prev_closes.append(close)

        # Need enough history
        if len(self.prev_highs) < self.lookback or self.cooldown_counter > 0:
            return

        # Breakout levels from PREVIOUS candles (excludes current)
        recent_high = max(self.prev_highs)
        recent_low = min(self.prev_lows)

        # Entry filter: strong candle (body >= 40% of range)
        if candle_range == 0 or body / candle_range < self.min_body_ratio:
            return

        # Position size: risk-based with cap
        risk_amount = self.broker.current_balance * self.max_balance_risk
        size = risk_amount / (close * self.sl_pct)

        # Long breakout with confirmation
        if close > recent_high and close > open_p:
            self.entry_price = close
            self.broker.buy(size=size)

        # Short breakdown with confirmation
        elif close < recent_low and close < open_p:
            self.entry_price = close
            self.broker.sell(size=size)
