"""
DayTrader v3 — M15 Trend Following with Pullback Entry + Fixed TP/SL + Intra-Candle Fills
Designed for M15 timeframe on BTC/USDT. 500x leverage, 0.02% comm, 0.01% slippage.

Filters (all must pass):
  1. EMA9 > EMA21 > EMA50           — strong stacked bull trend
  2. ADX(14) > 25                   — trending, not choppy
  3. Volume > 1.5 × avg20           — conviction surge
  4. Close within 0.3% above EMA9   — pullback near fast MA (buy dips)
  5. RSI(14) 45-60                  — momentum building, not exhausted

Exit:
  - TP: entry + 0.50%   (2:1 R:R)
  - SL: entry - 0.25%
  - Time: after 8 bars (~2h M15)
  - Trend break: EMA9 < EMA21

Risk: max 8 trades/day. Bracket fills at trigger price via high/low.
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
        self.vol_period = 20

        self.tp_pct = 0.0050    # 0.50%
        self.sl_pct = 0.0025    # 0.25%
        self.adx_threshold = 25.0
        self.vol_factor = 1.5
        self.pullback_pct = 0.003  # within 0.3% above EMA9

        self.position_size = 1.0
        self.max_bars_hold = 8
        self.max_trades_per_day = 8

        # --- Rolling buffers ---
        self.closes = []
        self.highs = []
        self.lows = []
        self.volumes = []

        # --- Trade management ---
        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.bars_held = 0
        self.daily_trades = 0
        self.current_day = None

    # ── Indicator math (simple recalc each candle) ──────────────────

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
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))

    @staticmethod
    def _adx(highs, lows, closes, period):
        """ADX with Wilder's smoothing. Returns (adx, pdi, mdi)."""
        n = period
        if len(closes) < n * 2:
            return None, None, None

        tr_list, pdm_list, ndm_list = [], [], []
        for i in range(1, len(highs)):
            h, l = highs[i], lows[i]
            ph, pl = highs[i - 1], lows[i - 1]
            pc = closes[i - 1]
            tr_list.append(max(h - l, abs(h - ph), abs(l - pl)))
            up, down = h - ph, pl - l
            pdm_list.append(up if up > down and up > 0 else 0)
            ndm_list.append(down if down > up and down > 0 else 0)

        alpha = 1.0 / n
        atr_s = sum(tr_list[:n]) / n
        pdi_s = sum(pdm_list[:n]) / n
        mdi_s = sum(ndm_list[:n]) / n
        dx_list = []
        for i in range(n, len(tr_list)):
            atr_s = atr_s * (1 - alpha) + tr_list[i] * alpha
            pdi_s = pdi_s * (1 - alpha) + pdm_list[i] * alpha
            mdi_s = mdi_s * (1 - alpha) + ndm_list[i] * alpha
            dx_list.append(abs(pdi_s - mdi_s) / atr_s * 100 if atr_s > 0 else 0)

        if len(dx_list) < n:
            return None, None, None
        adx_val = sum(dx_list[:n]) / n
        for i in range(n, len(dx_list)):
            adx_val = adx_val * (1 - alpha) + dx_list[i] * alpha

        return adx_val, pdi_s, mdi_s

    # ── Helpers ─────────────────────────────────────────────────────

    def _reset_trade_state(self):
        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.bars_held = 0

    @staticmethod
    def _log(label, price, extra=""):
        msg = f"[v3] {label} @ {price:.2f}"
        if extra:
            msg += f" | {extra}"
        print(msg)

    # ── Core update ─────────────────────────────────────────────────

    def update(self, current_candle):
        close = float(current_candle['close'])
        high = float(current_candle['high'])
        low = float(current_candle['low'])
        volume = float(current_candle.get('volume', 0))
        ts = current_candle.name

        # --- Daily trade counter ---
        import pandas as pd
        day = ts.date() if hasattr(ts, 'date') else pd.Timestamp(ts).date()
        if self.current_day != day:
            self.current_day = day
            self.daily_trades = 0

        # --- Accumulate history (trim to prevent O(n²) ADX calc) ---
        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)
        self.volumes.append(volume)

        # Trim to last 200 bars — Wilder's smoothing makes older data
        # contribution negligible; keeps ADX computation O(1) per candle
        MAXH = 200
        if len(self.closes) > MAXH:
            self.closes = self.closes[-MAXH:]
            self.highs = self.highs[-MAXH:]
            self.lows = self.lows[-MAXH:]
            self.volumes = self.volumes[-MAXH:]

        # --- Compute indicators ---
        ema9 = self._ema(self.closes, self.fast_period)
        ema21 = self._ema(self.closes, self.slow_period)
        ema50 = self._ema(self.closes, self.trend_period)
        rsi = self._rsi(self.closes, self.rsi_period)
        adx, pdi, mdi = self._adx(self.highs, self.lows, self.closes, self.adx_period)
        avg_vol = self._ema(self.volumes, self.vol_period)

        # Wait until all indicators ready
        if any(v is None for v in [ema9, ema21, ema50, rsi, adx, avg_vol]):
            return

        # --- Intra-candle bracket checks (SL/TP via high/low) ---
        if self.broker.has_open_position() and self.entry_price is not None:
            original_price = self.broker.current_price
            exited = False

            if low <= self.sl_price:
                self.broker.current_price = self.sl_price
                self.broker.close_position()
                self._log("SL", self.sl_price)
                exited = True
            elif high >= self.tp_price:
                self.broker.current_price = self.tp_price
                self.broker.close_position()
                self._log("TP", self.tp_price)
                exited = True

            self.broker.current_price = original_price

            if exited:
                self._reset_trade_state()
                return

            # Time-based exit
            self.bars_held += 1
            if self.bars_held >= self.max_bars_hold:
                self._log("TIME", close, f"bars={self.bars_held}")
                self.broker.close_position()
                self._reset_trade_state()
                return

            # Trend invalidation
            if ema9 < ema21:
                self._log("TREND", close)
                self.broker.close_position()
                self._reset_trade_state()
                return

        # --- Signal logic (LONG only) ---
        if self.broker.has_open_position():
            return

        if self.daily_trades >= self.max_trades_per_day:
            return

        # Filter 1: EMA9 > EMA21 > EMA50
        trend_bullish = (ema9 > ema21 and ema21 > ema50)

        # Filter 2: ADX > 25
        adx_ok = adx > self.adx_threshold

        # Filter 3: Volume surge
        vol_ok = volume > avg_vol * self.vol_factor

        # Filter 4: Pullback (close within 0.3% above EMA9)
        dist_pct = (close - ema9) / ema9
        pullback_ok = 0.0 < dist_pct < self.pullback_pct

        # Filter 5: RSI 45-60
        rsi_ok = 45.0 < rsi < 60.0

        long_signal = (trend_bullish and adx_ok and vol_ok and
                       pullback_ok and rsi_ok)

        # --- Entry ---
        if long_signal:
            if self.broker.buy(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 - self.sl_pct)
                self.tp_price = close * (1.0 + self.tp_pct)
                self.bars_held = 0
                self.daily_trades += 1
                self._log(
                    "LONG", close,
                    f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                    f"ADX={adx:.1f} RSI={rsi:.1f} "
                    f"dist={dist_pct*100:.2f}% day=#{self.daily_trades}"
                )
