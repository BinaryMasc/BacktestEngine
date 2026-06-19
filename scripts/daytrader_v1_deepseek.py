"""
DayTrader v1 — EMA crossover + RSI + ATR dynamic stops
Designed for M15 timeframe on BTC/USDT.

Signals:
  LONG:  EMA9 > EMA21  AND  RSI(14) > 50  AND  RSI(14) < 70
  EXIT:  EMA9 < EMA21  (trend break)
  STOP:  entry_price - (2.0 * ATR14)
  TAKE:  entry_price + (3.0 * ATR14)

Risk: 1 position at a time, fixed size.
"""

from strategies.base import BaseStrategy


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)

        # --- Parameters ---
        self.fast_period = 9
        self.slow_period = 21
        self.rsi_period = 14
        self.atr_period = 14
        self.atr_stop_mult = 2.0
        self.atr_take_mult = 3.0
        self.position_size = 1.0

        # --- Rolling buffers ---
        self.closes = []
        self.highs = []
        self.lows = []

        # --- Computed indicators ---
        self.ema_fast = None
        self.ema_slow = None
        self.rsi = None
        self.atr = None

        # --- Trade management ---
        self.entry_price = None
        self.stop_price = None
        self.take_price = None

    # ── Indicator math ──────────────────────────────────────────────

    @staticmethod
    def _ema(values, period):
        if len(values) < period:
            return None
        alpha = 2.0 / (period + 1)
        ema = sum(values[:period]) / period  # SMA seed
        for v in values[period:]:
            ema = alpha * v + (1 - alpha) * ema
        return ema

    @staticmethod
    def _rsi(values, period):
        if len(values) < period + 1:
            return None
        gains = 0.0
        losses = 0.0
        for i in range(-period, 0):
            delta = values[i] - values[i - 1]
            if delta > 0:
                gains += delta
            else:
                losses -= delta
        avg_gain = gains / period
        avg_loss = losses / period
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))

    @staticmethod
    def _atr(highs, lows, closes, period):
        if len(closes) < period + 1:
            return None
        tr_sum = 0.0
        for i in range(-period, 0):
            h = highs[i]
            l = lows[i]
            pc = closes[i - 1]
            tr = max(h - l, abs(h - pc), abs(l - pc))
            tr_sum += tr
        return tr_sum / period

    # ── Core update ─────────────────────────────────────────────────

    def update(self, current_candle):
        close = float(current_candle['close'])
        high = float(current_candle['high'])
        low = float(current_candle['low'])

        # --- Accumulate price history ---
        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)

        # --- Compute indicators ---
        self.ema_fast = self._ema(self.closes, self.fast_period)
        self.ema_slow = self._ema(self.closes, self.slow_period)
        self.rsi = self._rsi(self.closes, self.rsi_period)
        self.atr = self._atr(self.highs, self.lows, self.closes, self.atr_period)

        # Need enough data
        if self.atr is None or self.ema_fast is None or self.ema_slow is None or self.rsi is None:
            return

        # --- Risk management (stop-loss / take-profit) ---
        if self.broker.has_open_position() and self.entry_price is not None:
            if self.stop_price is not None and close <= self.stop_price:
                self._log("SL hit", close)
                self.broker.close_position()
                self._reset_trade_state()
                return
            if self.take_price is not None and close >= self.take_price:
                self._log("TP hit", close)
                self.broker.close_position()
                self._reset_trade_state()
                return

        # --- Signal logic ---
        trend_bullish = self.ema_fast > self.ema_slow
        rsi_ok = 50 < self.rsi < 70  # momentum but not overbought
        long_signal = trend_bullish and rsi_ok

        exit_signal = self.ema_fast < self.ema_slow  # trend turned bearish

        # --- Entry ---
        if long_signal and not self.broker.has_open_position():
            if self.broker.buy(size=self.position_size):
                self.entry_price = close
                self.stop_price = close - (self.atr_stop_mult * self.atr)
                self.take_price = close + (self.atr_take_mult * self.atr)
                self._log(
                    f"LONG  | entry={close:.2f}  "
                    f"SL={self.stop_price:.2f}  TP={self.take_price:.2f}  "
                    f"ATR={self.atr:.2f}",
                    close,
                )

        # --- Exit ---
        elif exit_signal and self.broker.has_open_position():
            self._log("EXIT (trend break)", close)
            self.broker.close_position()
            self._reset_trade_state()

    # ── Helpers ─────────────────────────────────────────────────────

    def _reset_trade_state(self):
        self.entry_price = None
        self.stop_price = None
        self.take_price = None

    @staticmethod
    def _log(label, price):
        print(f"[v1] {label} @ {price:.2f}")
