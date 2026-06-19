"""
DayTrader v2 — Stronger trend filter + volume + ADX confirmation.
Designed for M15 timeframe on BTC/USDT.

Signals:
  LONG:   EMA9 > EMA21  AND  EMA21 > EMA50  (stacked bull trend)
          AND ADX(14) > 20 (trending, not choppy)
          AND volume > 1.2 × avg volume (conviction)
          AND 50 < RSI < 65 (momentum, not exhausted)

  EXIT:   EMA9 < EMA21  AND  ADX < 25  (trend weakening)
          OR RSI > 75 (overbought exit)

  STOP:   entry - 1.5 * ATR14
  TAKE:   entry + 3.0 * ATR14

Key improvements over v1:
  - EMA50 filter: only trade in the direction of the longer-term trend
  - ADX filter: avoid choppy/range-bound markets  
  - Volume confirmation: only enter on above-average volume candles
  - Tighter SL (1.5x vs 2x ATR) with wider TP (3x) for better R:R
  - Stricter exit conditions reduce whipsaw
"""

from strategies.base import BaseStrategy


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)

        # --- Parameters ---
        self.fast_period = 9
        self.slow_period = 21
        self.trend_period = 50
        self.adx_period = 14
        self.rsi_period = 14
        self.atr_period = 14
        self.vol_period = 20
        self.atr_stop_mult = 1.5
        self.atr_take_mult = 3.0
        self.adx_threshold = 20.0
        self.vol_factor = 1.2
        self.position_size = 1.0

        # --- Rolling buffers ---
        self.closes = []
        self.highs = []
        self.lows = []
        self.volumes = []

        # --- Computed ---
        self.ema_fast = None
        self.ema_slow = None
        self.ema_trend = None
        self.adx = None
        self.rsi = None
        self.atr = None
        self.avg_volume = None

        # --- Trade management ---
        self.entry_price = None
        self.stop_price = None
        self.take_price = None

    # ── Indicators ─────────────────────────────────────────────────

    @staticmethod
    def _ema(values, period):
        if len(values) < period:
            return None
        alpha = 2.0 / (period + 1)
        ema = sum(values[:period]) / period
        for v in values[period:]:
            ema = alpha * v + (1 - alpha) * ema
        return ema

    @staticmethod
    def _rsi(values, period):
        if len(values) < period + 1:
            return None
        gains = losses = 0.0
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
        return 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))

    @staticmethod
    def _atr(highs, lows, closes, period):
        if len(closes) < period + 1:
            return None
        tr_sum = 0.0
        for i in range(-period, 0):
            h, l, pc = highs[i], lows[i], closes[i - 1]
            tr_sum += max(h - l, abs(h - pc), abs(l - pc))
        return tr_sum / period

    @staticmethod
    def _adx(highs, lows, closes, period):
        """Compute ADX using Wilder's smoothing."""
        if len(closes) < period * 2:
            return None
        # +DM, -DM, TR arrays
        tr_vals = []
        plus_dm = []
        minus_dm = []
        for i in range(1, len(highs)):
            h, l = highs[i], lows[i]
            ph, pl = highs[i - 1], lows[i - 1]
            tr = max(h - l, abs(h - ph), abs(l - pl))
            tr_vals.append(tr)
            up = h - ph
            down = pl - l
            plus_dm.append(up if up > down and up > 0 else 0)
            minus_dm.append(down if down > up and down > 0 else 0)

        # Wilder smoothing (period as smoothing constant)
        atr_s = sum(tr_vals[:period]) / period
        pdi_s = sum(plus_dm[:period]) / period
        mdi_s = sum(minus_dm[:period]) / period

        smooth = 1.0 / period
        dx_vals = []
        for i in range(period, len(tr_vals)):
            atr_s = atr_s * (1 - smooth) + tr_vals[i] * smooth
            pdi_s = pdi_s * (1 - smooth) + plus_dm[i] * smooth
            mdi_s = mdi_s * (1 - smooth) + minus_dm[i] * smooth
            if atr_s > 0:
                dx = abs(pdi_s - mdi_s) / atr_s * 100
            else:
                dx = 0
            dx_vals.append(dx)

        # ADX = smoothed DX
        if not dx_vals:
            return None
        adx_val = sum(dx_vals[:period]) / period
        for i in range(period, len(dx_vals)):
            adx_val = adx_val * (1 - smooth) + dx_vals[i] * smooth
        return adx_val

    # ── Core update ─────────────────────────────────────────────────

    def update(self, current_candle):
        close = float(current_candle['close'])
        high = float(current_candle['high'])
        low = float(current_candle['low'])
        volume = float(current_candle.get('volume', 0))

        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)
        self.volumes.append(volume)

        # --- Compute indicators ---
        self.ema_fast = self._ema(self.closes, self.fast_period)
        self.ema_slow = self._ema(self.closes, self.slow_period)
        self.ema_trend = self._ema(self.closes, self.trend_period)
        self.rsi = self._rsi(self.closes, self.rsi_period)
        self.atr = self._atr(self.highs, self.lows, self.closes, self.atr_period)
        self.adx = self._adx(self.highs, self.lows, self.closes, self.adx_period)
        self.avg_volume = self._ema(self.volumes, self.vol_period)

        # Wait until all indicators are ready
        if any(v is None for v in [
            self.ema_fast, self.ema_slow, self.ema_trend,
            self.rsi, self.atr, self.adx, self.avg_volume,
        ]):
            return

        # --- Risk management ---
        if self.broker.has_open_position() and self.entry_price is not None:
            if self.stop_price is not None and close <= self.stop_price:
                self._log("SL", close)
                self.broker.close_position()
                self._reset_trade_state()
                return
            if self.take_price is not None and close >= self.take_price:
                self._log("TP", close)
                self.broker.close_position()
                self._reset_trade_state()
                return

        # --- Signal conditions ---
        # Trend: EMAs stacked bullishly AND ADX confirms trending
        trend_bullish = (
            self.ema_fast > self.ema_slow
            and self.ema_slow > self.ema_trend
            and self.adx > self.adx_threshold
        )

        # Volume: above average
        volume_ok = volume > self.avg_volume * self.vol_factor

        # RSI: momentum zone
        rsi_ok = 50 < self.rsi < 65

        long_signal = trend_bullish and volume_ok and rsi_ok

        # Exit: EMA9 crosses below EMA21 and ADX weakening (trend dying)
        exit_signal = (
            self.ema_fast < self.ema_slow
            and self.adx < 25
        )
        # Also exit on overbought RSI
        overbought_exit = self.rsi > 75

        # --- Entry ---
        if long_signal and not self.broker.has_open_position():
            if self.broker.buy(size=self.position_size):
                self.entry_price = close
                self.stop_price = close - (self.atr_stop_mult * self.atr)
                self.take_price = close + (self.atr_take_mult * self.atr)
                self._log(
                    f"LONG | E={close:.0f} SL={self.stop_price:.0f} "
                    f"TP={self.take_price:.0f} ADX={self.adx:.1f}",
                    close,
                )

        # --- Exit ---
        elif (exit_signal or overbought_exit) and self.broker.has_open_position():
            reason = "WEAK" if exit_signal else "OB"
            self._log(f"EXIT({reason})", close)
            self.broker.close_position()
            self._reset_trade_state()

    # ── Helpers ─────────────────────────────────────────────────────

    def _reset_trade_state(self):
        self.entry_price = None
        self.stop_price = None
        self.take_price = None

    @staticmethod
    def _log(label, price):
        print(f"[v2] {label} @ {price:.2f}")
