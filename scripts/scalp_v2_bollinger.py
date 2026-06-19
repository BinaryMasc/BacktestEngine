"""
Scalp Strategy v2b: Mean Reversion with Bollinger (corrected)
- Bollinger bands on previous N candles (exclude current for clean signal)
- Only trade when price is at band extreme AND showing reversal candle
- Very tight stops: 0.15% max loss
- Exit at SMA midline or on adverse continuation
- Consecutive-loss circuit breaker
"""
from strategies.base import BaseStrategy
from collections import deque
import math


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.period = 20
        self.num_std = 2.0
        self.max_risk_pct = 0.01     # 1% max account risk per trade
        self.tp_to_sl_ratio = 1.5     # target is 1.5x stop

        # Stop/target as % of price
        self.sl_pct = 0.0012          # 0.12% stop
        self.tp_pct = self.sl_pct * self.tp_to_sl_ratio

        self.consecutive_losses = 0
        self.max_consecutive_losses = 3
        self.loss_cooldown = 20       # wait 20 candles after 3 consecutive losses

        self.closes = deque(maxlen=self.period)
        self.reversal_cooldown = 0
        self.entry_price = 0

    def bollinger(self):
        """Return (sma, upper, lower) or (None, None, None)."""
        if len(self.closes) < self.period:
            return None, None, None
        closes_list = list(self.closes)
        sma = sum(closes_list) / len(closes_list)
        variance = sum((c - sma) ** 2 for c in closes_list) / len(closes_list)
        std = math.sqrt(variance)
        upper = sma + self.num_std * std
        lower = sma - self.num_std * std
        return sma, upper, lower

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']
        open_p = candle['open']

        # Reversal cooldown
        if self.reversal_cooldown > 0:
            self.reversal_cooldown -= 1

        # Manage open position
        if self.broker.has_open_position():
            pos = self.broker.position
            sma, _, _ = self.bollinger()

            pnl_pct = (close - self.entry_price) / self.entry_price
            if pos.side == 'short':
                pnl_pct = -pnl_pct

            # Take profit
            if pnl_pct >= self.tp_pct:
                self.broker.close_position()
                if pnl_pct > 0:
                    self.consecutive_losses = 0
                else:
                    self.consecutive_losses += 1
                self.reversal_cooldown = 3
                return

            # Stop loss
            if pnl_pct <= -self.sl_pct:
                self.broker.close_position()
                self.consecutive_losses += 1
                self.reversal_cooldown = 5
                return

            # Exit at SMA midline (mean reversion complete)
            if sma is not None:
                if pos.side == 'long' and close >= sma:
                    self.broker.close_position()
                    self.consecutive_losses = 0
                    self.reversal_cooldown = 2
                elif pos.side == 'short' and close <= sma:
                    self.broker.close_position()
                    self.consecutive_losses = 0
                    self.reversal_cooldown = 2
            return

        # Append current to closes for NEXT candle's band calc
        self.closes.append(close)

        if len(self.closes) < self.period:
            return

        # Circuit breaker
        if self.consecutive_losses >= self.max_consecutive_losses:
            if self.reversal_cooldown > 0:
                return
            self.consecutive_losses = 0  # reset after cooldown

        if self.reversal_cooldown > 0:
            return

        # Compute bands from PREVIOUS candles
        prev_closes = list(self.closes)[:-1]  # exclude current
        if len(prev_closes) < self.period:
            return

        sma = sum(prev_closes) / len(prev_closes)
        variance = sum((c - sma) ** 2 for c in prev_closes) / len(prev_closes)
        std = math.sqrt(variance)
        upper = sma + self.num_std * std
        lower = sma - self.num_std * std
        band_width = upper - lower

        if band_width == 0:
            return

        # Position size
        risk_amount = self.broker.current_balance * self.max_risk_pct
        size = risk_amount / (close * self.sl_pct)

        # Distance from bands as fraction of band_width
        dist_from_lower = (close - lower) / band_width
        dist_from_upper = (upper - close) / band_width

        # LONG: oversold + bullish reversal candle
        # Price near/below lower band AND candle closes above its open
        if dist_from_lower < 0.15 and close > open_p:
            self.entry_price = close
            self.broker.buy(size=size)

        # SHORT: overbought + bearish reversal candle
        elif dist_from_upper < 0.15 and close < open_p:
            self.entry_price = close
            self.broker.sell(size=size)
