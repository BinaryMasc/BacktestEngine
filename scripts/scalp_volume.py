"""
Scalp Strategy 3: Volume-Confirmed Momentum
- Uses volume surge (>1.5x recent median) as confirmation filter
- Long only when: volume up + close > open + close above VWAP
- Short only when: volume up + close < open + close below VWAP
- Trailing exit when momentum fades
- Volume-weighted position sizing
"""
from strategies.base import BaseStrategy
from collections import deque
import math


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.vol_window = 30            # volume lookback
        self.vwap_window = 50           # VWAP lookback
        self.momentum_window = 5        # recent momentum
        self.vol_mult = 1.4             # volume must be > median * this
        self.risk_per_trade = 0.015
        self.min_candle_pct = 0.03      # minimum candle body % to trade
        self.trailing_pct = 0.06        # trail stop at 0.06% from best price

        self.volumes = deque(maxlen=self.vol_window)
        self.typical_prices = deque(maxlen=self.vwap_window)
        self.vwap_volumes = deque(maxlen=self.vwap_window)
        self.body_pcts = deque(maxlen=50)
        self.best_price = 0
        self.entry_price = 0

    def median_volume(self):
        if len(self.volumes) < 5:
            return 0
        sorted_vols = sorted(self.volumes)
        n = len(sorted_vols)
        return sorted_vols[n // 2]

    def vwap(self):
        if len(self.typical_prices) == 0:
            return None
        total_pv = sum(tp * v for tp, v in zip(self.typical_prices, self.vwap_volumes))
        total_v = sum(self.vwap_volumes)
        return total_pv / total_v if total_v > 0 else None

    def avg_body_pct(self):
        if len(self.body_pcts) == 0:
            return 0.05
        return sum(self.body_pcts) / len(self.body_pcts)

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']
        open_p = candle['open']
        volume = candle['volume']

        typical = (high + low + close) / 3
        body_pct = abs(close - open_p) / open_p * 100 if open_p > 0 else 0

        self.volumes.append(volume)
        self.typical_prices.append(typical)
        self.vwap_volumes.append(volume)
        self.body_pcts.append(body_pct)

        # Manage open position with trailing stop
        if self.broker.has_open_position():
            pos = self.broker.position
            if pos.side == 'long':
                self.best_price = max(self.best_price, high)
            else:
                self.best_price = min(self.best_price, high) if self.best_price == 0 else min(self.best_price, low)

            # Trailing exit
            if pos.side == 'long':
                trail = self.best_price * (1 - self.trailing_pct / 100)
                if close <= trail:
                    self.broker.close_position()
            else:
                trail = self.best_price * (1 + self.trailing_pct / 100)
                if close >= trail:
                    self.broker.close_position()

            # Also exit on momentum reversal
            if pos.side == 'long' and close < open_p and volume > self.median_volume() * 1.2:
                self.broker.close_position()
            elif pos.side == 'short' and close > open_p and volume > self.median_volume() * 1.2:
                self.broker.close_position()
            return

        # Entry logic
        med_vol = self.median_volume()
        vwap_val = self.vwap()
        avg_body = self.avg_body_pct()

        if med_vol == 0 or vwap_val is None:
            return

        # Volume surge check
        vol_surge = volume > med_vol * self.vol_mult

        # Candle is meaningful (not a doji)
        meaningful_candle = body_pct > self.min_candle_pct

        if not vol_surge or not meaningful_candle:
            return

        atr_est = abs(high - low) if abs(high - low) > 50 else 150
        size = (self.broker.current_balance * self.risk_per_trade) / atr_est

        # Long: bullish candle above VWAP
        if close > open_p and close > vwap_val and open_p > vwap_val:
            self.entry_price = close
            self.best_price = close
            self.broker.buy(size=size)

        # Short: bearish candle below VWAP
        elif close < open_p and close < vwap_val and open_p < vwap_val:
            self.entry_price = close
            self.best_price = close
            self.broker.sell(size=size)
