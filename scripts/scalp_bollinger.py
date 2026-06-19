"""
Scalp Strategy 2: Bollinger Band Mean Reversion
- Computes 20-period SMA and 2-std bands
- Short when price touches upper band (overbought)
- Long when price touches lower band (oversold)
- Exit when price crosses back through the middle band (SMA)
- Uses ATR-based position sizing
"""
from strategies.base import BaseStrategy
from collections import deque
import math


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.period = 20               # SMA/BB period
        self.num_std = 2.0             # band width in std deviations
        self.atr_period = 14
        self.risk_per_trade = 0.015    # 1.5% risk per trade
        self.min_signal_strength = 0.7 # how far into the band (0-1)

        self.closes = deque(maxlen=self.period)
        self.highs = deque(maxlen=self.atr_period)
        self.lows = deque(maxlen=self.atr_period)
        self.closes_full = deque(maxlen=self.atr_period + 1)
        self.true_ranges = deque(maxlen=self.atr_period)
        self.entry_price = 0

    def sma(self):
        if len(self.closes) < self.period:
            return None
        return sum(self.closes) / len(self.closes)

    def stddev(self):
        if len(self.closes) < self.period:
            return None
        avg = self.sma()
        variance = sum((c - avg) ** 2 for c in self.closes) / len(self.closes)
        return math.sqrt(variance)

    def atr(self):
        if len(self.true_ranges) < self.atr_period:
            return None
        return sum(self.true_ranges) / len(self.true_ranges)

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']

        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)
        self.closes_full.append(close)

        # Compute true range
        if len(self.closes_full) >= 2:
            prev_close = list(self.closes_full)[-2]
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            self.true_ranges.append(tr)

        # Manage open position
        if self.broker.has_open_position():
            pos = self.broker.position
            sma_val = self.sma()
            std_val = self.stddev()
            atr_val = self.atr()

            if sma_val is None or std_val is None or atr_val is None:
                return

            # Exit when price crosses middle band in our favor
            # Long: exit when price rises above SMA
            # Short: exit when price falls below SMA
            if pos.side == 'long' and close >= sma_val:
                self.broker.close_position()
            elif pos.side == 'short' and close <= sma_val:
                self.broker.close_position()
            else:
                # Stop loss at 2*ATR adverse move
                pnl_pct = (close - self.entry_price) / self.entry_price
                if pos.side == 'short':
                    pnl_pct = -pnl_pct
                sl_pct = 2 * atr_val / close
                if pnl_pct <= -sl_pct:
                    self.broker.close_position()
            return

        # Look for new entry
        sma_val = self.sma()
        std_val = self.stddev()
        atr_val = self.atr()
        if sma_val is None or std_val is None or atr_val is None:
            return

        upper_band = sma_val + self.num_std * std_val
        lower_band = sma_val - self.num_std * std_val
        band_width = upper_band - lower_band

        if band_width == 0:
            return

        size = (self.broker.current_balance * self.risk_per_trade) / atr_val

        # Oversold: price is near or below lower band
        penetration_down = (lower_band - close) / (band_width * 0.5)
        if penetration_down > self.min_signal_strength:
            self.entry_price = close
            self.broker.buy(size=size)

        # Overbought: price is near or above upper band
        penetration_up = (close - upper_band) / (band_width * 0.5)
        if penetration_up > self.min_signal_strength:
            self.entry_price = close
            self.broker.sell(size=size)
