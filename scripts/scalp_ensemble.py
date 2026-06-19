"""
Scalp Strategy 5: Multi-Signal Ensemble
Combines 4 sub-signals into a confidence score (0..4):
  1. Momentum: is short-term EMA above long-term EMA? (+1)
  2. Volume: is volume above recent median? (+1)
  3. Volatility: is ATR in optimal regime? (+1)
  4. Trend-filter: is price above/below VWAP? (+1)

- Long only when confidence >= 3 and all core signals agree
- Short only when confidence >= 3 and all core signals agree
- Position size proportional to confidence score
- ATR-based dynamic TP/SL
- Avoids trading in extreme volatility (tail risk protection)
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        # Signal parameters
        self.fast_ema_period = 9
        self.slow_ema_period = 26
        self.vol_window = 30
        self.atr_period = 14
        self.atr_median_window = 100
        self.vwap_window = 60

        # Risk parameters
        self.base_risk = 0.01         # 1% risk per trade at confidence=3
        self.max_risk = 0.025         # 2.5% at confidence=4
        self.atr_sl_mult = 1.5
        self.atr_tp_mult = 2.2
        self.min_confidence = 3       # need 3+ out of 4 signals
        self.cooldown = 3
        self.tail_risk_atr_mult = 3.5 # skip if ATR > 3.5x median

        # State
        self.closes = deque(maxlen=max(self.slow_ema_period, self.vwap_window,
                                        self.atr_period + 1, self.atr_median_window))
        self.highs = deque(maxlen=self.atr_period)
        self.lows = deque(maxlen=self.atr_period)
        self.volumes = deque(maxlen=self.vol_window)
        self.vwap_prices = deque(maxlen=self.vwap_window)
        self.vwap_vols = deque(maxlen=self.vwap_window)
        self.true_ranges = deque(maxlen=self.atr_period)
        self.atr_history = deque(maxlen=self.atr_median_window)

        self.entry_price = 0
        self.target_price = 0
        self.stop_price = 0
        self.cooldown_counter = 0

    # --- Indicators ---
    def ema(self, period):
        """Compute EMA from stored closes."""
        closes = list(self.closes)
        if len(closes) < period:
            return None
        subset = closes[-period:]
        k = 2.0 / (period + 1)
        ema_val = subset[0]
        for price in subset[1:]:
            ema_val = price * k + ema_val * (1 - k)
        return ema_val

    def median_volume(self):
        if len(self.volumes) < 5:
            return 0
        return sorted(self.volumes)[len(self.volumes) // 2]

    def atr(self):
        if len(self.true_ranges) < self.atr_period:
            return None
        return sum(self.true_ranges) / len(self.true_ranges)

    def median_atr(self):
        if len(self.atr_history) < 10:
            return None
        return sorted(self.atr_history)[len(self.atr_history) // 2]

    def vwap(self):
        if len(self.vwap_prices) == 0:
            return None
        total_pv = sum(tp * v for tp, v in zip(self.vwap_prices, self.vwap_vols))
        total_v = sum(self.vwap_vols)
        return total_pv / total_v if total_v > 0 else None

    # --- Signal scoring ---
    def signal_momentum(self, close):
        """+1 if fast EMA > slow EMA (uptrend), -1 if downtrend, 0 otherwise."""
        fast = self.ema(self.fast_ema_period)
        slow = self.ema(self.slow_ema_period)
        if fast is None or slow is None:
            return 0
        if fast > slow:
            return 1
        elif fast < slow:
            return -1
        return 0

    def signal_volume(self, volume):
        """+1 if volume surge, 0 otherwise."""
        med = self.median_volume()
        if med == 0:
            return 0
        return 1 if volume > med * 1.2 else 0

    def signal_volatility(self):
        """+1 if ATR in sweet spot, 0 otherwise."""
        atr_val = self.atr()
        med_atr = self.median_atr()
        if atr_val is None or med_atr is None:
            return 0
        ratio = atr_val / med_atr
        return 1 if 0.4 <= ratio <= 2.0 else 0

    def signal_trend(self, close):
        """+1 if price > VWAP (bull), -1 if price < VWAP (bear)."""
        v = self.vwap()
        if v is None:
            return 0
        if close > v:
            return 1
        elif close < v:
            return -1
        return 0

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']
        open_p = candle['open']
        volume = candle['volume']
        typical = (high + low + close) / 3

        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)
        self.volumes.append(volume)
        self.vwap_prices.append(typical)
        self.vwap_vols.append(volume)

        if len(self.closes) >= 2:
            prev_close = list(self.closes)[-2]
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            self.true_ranges.append(tr)
            self.atr_history.append(tr)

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

        # Compute all signals
        sig_mom = self.signal_momentum(close)
        sig_vol = self.signal_volume(volume)
        sig_vlt = self.signal_volatility()
        sig_trd = self.signal_trend(close)

        # Skip if we don't have all indicators
        if sig_mom == 0 and sig_trd == 0 and sig_vol == 0:
            return

        # Tail-risk filter
        atr_val = self.atr()
        med_atr = self.median_atr()
        if atr_val is None or med_atr is None:
            return
        if atr_val > med_atr * self.tail_risk_atr_mult:
            return  # extreme volatility, stay out

        # Build confidence for long and short directions
        long_signals = 0
        long_score = 0
        short_signals = 0
        short_score = 0

        # Momentum
        if sig_mom == 1:
            long_signals += 1
            long_score += 1
        elif sig_mom == -1:
            short_signals += 1
            short_score += 1

        # Volume (direction-agnostic)
        if sig_vol == 1:
            long_score += 1
            short_score += 1

        # Volatility (direction-agnostic, but counted as signal if active)
        if sig_vlt == 1:
            long_signals += 1
            short_signals += 1
            long_score += 1
            short_score += 1

        # Trend
        if sig_trd == 1:
            long_signals += 1
            long_score += 1
        elif sig_trd == -1:
            short_signals += 1
            short_score += 1

        # Position size based on confidence
        if long_score >= self.min_confidence:
            confidence = long_score
            # Also require momentum+trend to agree (core signals)
            if sig_mom != 1 or sig_trd != 1:
                return
            risk_mult = self.base_risk + (confidence - self.min_confidence) * (self.max_risk - self.base_risk)
            size = (self.broker.current_balance * risk_mult) / (atr_val * self.atr_sl_mult)
            self.entry_price = close
            self.stop_price = close - atr_val * self.atr_sl_mult
            self.target_price = close + atr_val * self.atr_tp_mult
            self.broker.buy(size=size)

        elif short_score >= self.min_confidence:
            confidence = short_score
            if sig_mom != -1 or sig_trd != -1:
                return
            risk_mult = self.base_risk + (confidence - self.min_confidence) * (self.max_risk - self.base_risk)
            size = (self.broker.current_balance * risk_mult) / (atr_val * self.atr_sl_mult)
            self.entry_price = close
            self.stop_price = close + atr_val * self.atr_sl_mult
            self.target_price = close - atr_val * self.atr_tp_mult
            self.broker.sell(size=size)
