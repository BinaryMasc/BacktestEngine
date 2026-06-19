"""
Scalp Strategy v5b: Bollinger Mean Reversion (Fixed)
Fixes from v1 Bollinger analysis:
- 52.3% win rate is good, but avg loss >> avg win
- FIX: Tight 0.1% SL, wider 0.3% TP
- FIX: Only trade when bands are wide enough (volatility provides room)
- FIX: Wait for reversal candle confirmation (not just band touch)
- FIX: Fixed position size to control commissions
"""
from strategies.base import BaseStrategy
from collections import deque
import math


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.period = 20
        self.num_std = 2.0
        
        self.fixed_size = 1.0           # BTC
        self.tp_pct = 0.0030            # 0.30% take profit
        self.sl_pct = 0.0010            # 0.10% stop loss
        self.cooldown = 3
        self.min_band_width_pct = 0.003 # bands must be >0.3% wide

        self.closes = deque(maxlen=self.period)
        self.entry_price = 0
        self.cooldown_counter = 0

    def update(self, candle):
        close = candle['close']
        open_p = candle['open']

        self.closes.append(close)

        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        # ---- Manage position ----
        if self.broker.has_open_position():
            pos = self.broker.position
            pnl_pct = (close - self.entry_price) / self.entry_price
            if pos.side == 'short':
                pnl_pct = -pnl_pct

            if pnl_pct >= self.tp_pct or pnl_pct <= -self.sl_pct:
                self.broker.close_position()
                self.cooldown_counter = self.cooldown

            # Also exit at midline for faster cycling
            if len(self.closes) >= self.period:
                sma = sum(self.closes) / len(self.closes)
                if (pos.side == 'long' and close >= sma) or (pos.side == 'short' and close <= sma):
                    if pnl_pct > 0:  # only exit at SMA if profitable
                        self.broker.close_position()
                        self.cooldown_counter = 2
            return

        if self.cooldown_counter > 0:
            return

        if len(self.closes) < self.period:
            return

        # Compute bands from PREVIOUS candles
        prev = list(self.closes)[:-1]
        if len(prev) < self.period:
            return
        sma = sum(prev) / len(prev)
        variance = sum((c - sma)**2 for c in prev) / len(prev)
        std = math.sqrt(variance)
        upper = sma + self.num_std * std
        lower = sma - self.num_std * std
        band_width = upper - lower

        # Band width filter
        if band_width / sma < self.min_band_width_pct:
            return

        # Position in bands
        pos_in_band = (close - lower) / band_width if band_width > 0 else 0.5

        # LONG: oversold (bottom 20% of bands) + bullish candle
        if pos_in_band <= 0.20 and close > open_p:
            self.entry_price = close
            self.broker.buy(size=self.fixed_size)

        # SHORT: overbought (top 20% of bands) + bearish candle
        elif pos_in_band >= 0.80 and close < open_p:
            self.entry_price = close
            self.broker.sell(size=self.fixed_size)
