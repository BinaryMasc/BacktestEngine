"""
Scalp Strategy 4: Adaptive ATR Scalper
- Uses ATR to dynamically size positions and set stops
- Volatility regime filter: only trade when ATR is in a sweet spot
  (not too flat = no opportunity, not too wild = too risky)
- RSI filter to avoid chasing
- Two exit methods:
  1. Fixed R:R target (risk 1, target 1.5-2)
  2. ATR trailing stop
- Morning/volume-session bias filter
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.atr_period = 14
        self.atr_median_window = 100    # to detect volatility regime
        self.rsi_period = 10

        self.risk_per_trade = 0.015     # 1.5% risk
        self.rr_target = 1.8            # risk:reward
        self.atr_sl_mult = 1.5          # stop at 1.5 ATR
        self.atr_tp_mult = 2.7          # target at ATR * R:R
        self.rsi_oversold = 30
        self.rsi_overbought = 70
        self.vol_regime_min_ratio = 0.4 # ATR must be > 40% of median
        self.vol_regime_max_ratio = 2.5 # ATR must be < 250% of median
        self.cooldown = 2

        self.highs = deque(maxlen=self.atr_period)
        self.lows = deque(maxlen=self.atr_period)
        self.closes_full = deque(maxlen=self.atr_period + 1)
        self.true_ranges = deque(maxlen=self.atr_period)
        self.atr_history = deque(maxlen=self.atr_median_window)
        self.gains = deque(maxlen=self.rsi_period)
        self.losses = deque(maxlen=self.rsi_period)
        self.entry_price = 0
        self.stop_price = 0
        self.target_price = 0
        self.cooldown_counter = 0

    def atr(self):
        if len(self.true_ranges) < self.atr_period:
            return None
        return sum(self.true_ranges) / len(self.true_ranges)

    def median_atr(self):
        if len(self.atr_history) < 10:
            return None
        return sorted(self.atr_history)[len(self.atr_history) // 2]

    def rsi(self):
        if len(self.gains) < self.rsi_period or len(self.losses) < self.rsi_period:
            return None
        avg_gain = sum(self.gains) / len(self.gains)
        avg_loss = sum(self.losses) / len(self.losses)
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']
        open_p = candle['open']

        self.highs.append(high)
        self.lows.append(low)
        self.closes_full.append(close)

        # True Range
        if len(self.closes_full) >= 2:
            prev_close = list(self.closes_full)[-2]
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            self.true_ranges.append(tr)
            self.atr_history.append(tr)

        # RSI components
        if len(self.closes_full) >= 2:
            prev_close = list(self.closes_full)[-2]
            change = close - prev_close
            self.gains.append(max(change, 0))
            self.losses.append(max(-change, 0))

        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        # Manage open position
        if self.broker.has_open_position():
            pos = self.broker.position
            if pos.side == 'long':
                if close >= self.target_price or close <= self.stop_price:
                    self.broker.close_position()
                    self.cooldown_counter = self.cooldown
            else:
                if close <= self.target_price or close >= self.stop_price:
                    self.broker.close_position()
                    self.cooldown_counter = self.cooldown
            return

        if self.cooldown_counter > 0:
            return

        # Need indicators
        atr_val = self.atr()
        med_atr = self.median_atr()
        rsi_val = self.rsi()
        if atr_val is None or med_atr is None or rsi_val is None:
            return

        # Volatility regime filter
        vol_ratio = atr_val / med_atr
        in_vol_regime = (self.vol_regime_min_ratio <= vol_ratio <= self.vol_regime_max_ratio)
        if not in_vol_regime:
            return

        # Position size
        size = (self.broker.current_balance * self.risk_per_trade) / (atr_val * self.atr_sl_mult)

        # Long setup: oversold + bullish candle
        if (rsi_val < self.rsi_oversold and close > open_p):
            self.entry_price = close
            self.stop_price = close - atr_val * self.atr_sl_mult
            self.target_price = close + atr_val * self.atr_tp_mult
            self.broker.buy(size=size)

        # Short setup: overbought + bearish candle
        elif (rsi_val > self.rsi_overbought and close < open_p):
            self.entry_price = close
            self.stop_price = close + atr_val * self.atr_sl_mult
            self.target_price = close - atr_val * self.atr_tp_mult
            self.broker.sell(size=size)
