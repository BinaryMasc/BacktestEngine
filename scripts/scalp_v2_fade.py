"""
Scalp Strategy v2e: Volatility Fade Scalper
- Fades volatility spikes: after a large candle, trade the mean reversion
- Wait for a big candle (>1.5x avg range), then fade it next candle
- Only trade if the spike is an outlier (not a trend day)
- Uses candle pattern confirmation for entry
- Very strict filters, very tight stops
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.range_window = 50            # for average range
        self.vol_spike_mult = 1.8         # spike = range > avg * this
        self.vol_collapse_mult = 2.5      # skip if too volatile (trend day)
        self.sl_pct = 0.001               # 0.1% stop
        self.tp_pct = 0.0015              # 0.15% target
        self.risk_per_trade = 0.007       # 0.7% risk
        self.max_size = 12.0
        self.cooldown = 5
        self.min_wick_ratio = 0.6         # reversal candle must have wick

        self.ranges = deque(maxlen=self.range_window)
        self.last_candle = None           # (o, h, l, c)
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

        self.ranges.append(candle_range)

        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        # Manage open position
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

        avg_r = self.avg_range()
        if avg_r == 0 or self.last_candle is None:
            self.last_candle = (open_p, high, low, close)
            return

        prev_o, prev_h, prev_l, prev_c = self.last_candle
        prev_range = prev_h - prev_l

        # Store current candle for next tick
        self.last_candle = (open_p, high, low, close)

        # Filter: previous candle must be a volatility spike
        if prev_range < avg_r * self.vol_spike_mult:
            return

        # Filter: skip extreme volatility (trend days)
        if prev_range > avg_r * self.vol_collapse_mult:
            return

        # Filter: require at least some history
        if len(self.ranges) < self.range_window:
            return

        # Position size
        risk_amount = self.broker.current_balance * self.risk_per_trade
        size = min(risk_amount / (close * self.sl_pct), self.max_size)

        # Determine spike direction
        prev_body = prev_c - prev_o
        spike_up = prev_body > 0    # big green candle

        # For a fade, we want the current candle to show reversal
        body = close - open_p
        upper_wick = high - max(open_p, close)
        lower_wick = min(open_p, close) - low

        if spike_up:
            # Fade an up-spike: look for bearish reversal candle
            # Current candle should close lower, with upper wick showing rejection
            if body < 0 and upper_wick > abs(body) * self.min_wick_ratio:
                self.entry_price = close
                self.broker.sell(size=size)
        else:
            # Fade a down-spike: look for bullish reversal candle
            if body > 0 and lower_wick > abs(body) * self.min_wick_ratio:
                self.entry_price = close
                self.broker.buy(size=size)
