"""
DayTrader v9h — Relaxed Pullback + ATR Stop Loss (LONG + SHORT)
M30 BTC/USDT. 500x leverage, 0.02% comm, 0.01% slippage.

Goal: increase trade frequency from 59 → 100+ while keeping WR > 55%.
ATR-based SL absorbs bad entries, so we can relax filters more aggressively.

Changes vs v9f:
  - ADX threshold: 22 → 20 (more trend signals)
  - RSI range: 38-58 → 35-65 (catch earlier/later pullbacks)
  - Zone buffer: 0.5% → 0.7% (wider pullback zone = more candles qualify)
  - DI filter KEPT — critical for WR

LONG:
  1. EMA9 > EMA21 > EMA50          — uptrend
  2. Close <= EMA9*1.007 AND close >= EMA21*0.993  — wider pullback zone
  3. ADX(14) > 20                  — relaxed trend strength
  4. DI+ > DI-                      — bullish direction
  5. RSI 35-65                    — relaxed pullback range

SHORT:
  1. EMA9 < EMA21 < EMA50          — downtrend
  2. Close >= EMA9*0.993 AND close <= EMA21*1.007
  3. ADX(14) > 20
  4. DI- > DI+                      — bearish direction
  5. RSI 35-65

Exit: TP 0.60%, SL = 2.0 * ATR(14), Time 12 bars.
"""

from strategies.base import BaseStrategy


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)

        self.fast_period = 9
        self.slow_period = 21
        self.trend_period = 50
        self.adx_period = 14
        self.rsi_period = 14

        self.tp_pct = 0.0060
        self.atr_mult = 2.0
        self.adx_threshold = 20.0
        self.zone_buffer = 0.007   # 0.7% — wider pullback zone

        self.position_size = 1.0
        self.max_bars_hold = 12

        self.closes = []
        self.highs = []
        self.lows = []

        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.position_side = None
        self.bars_held = 0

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
    def _adx_di(highs, lows, closes, period):
        n = period
        if len(closes) < n * 2:
            return None, None, None, None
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
            return None, None, None, None
        adx_val = sum(dx_list[:n]) / n
        for i in range(n, len(dx_list)):
            adx_val = adx_val * (1 - alpha) + dx_list[i] * alpha
        return adx_val, pdi_s, mdi_s, atr_s

    def _reset_trade_state(self):
        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.position_side = None
        self.bars_held = 0

    @staticmethod
    def _log(label, price, extra=""):
        msg = f"[v9h] {label} @ {price:.2f}"
        if extra:
            msg += f" | {extra}"
        print(msg)

    def update(self, current_candle):
        close = float(current_candle['close'])
        high = float(current_candle['high'])
        low = float(current_candle['low'])

        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)

        MAXH = 200
        if len(self.closes) > MAXH:
            self.closes = self.closes[-MAXH:]
            self.highs = self.highs[-MAXH:]
            self.lows = self.lows[-MAXH:]

        ema9 = self._ema(self.closes, self.fast_period)
        ema21 = self._ema(self.closes, self.slow_period)
        ema50 = self._ema(self.closes, self.trend_period)
        rsi = self._rsi(self.closes, self.rsi_period)
        adx, pdi, mdi, atr = self._adx_di(self.highs, self.lows, self.closes, self.adx_period)

        if any(v is None for v in [ema9, ema21, ema50, rsi, adx, pdi, mdi, atr]):
            return

        # --- Bracket checks ---
        if self.broker.has_open_position() and self.entry_price is not None:
            original = self.broker.current_price
            ex = False

            if self.position_side == 'long':
                if low <= self.sl_price:
                    self.broker.current_price = self.sl_price
                    self.broker.close_position()
                    self._log("SL", self.sl_price)
                    ex = True
                elif high >= self.tp_price:
                    self.broker.current_price = self.tp_price
                    self.broker.close_position()
                    self._log("TP", self.tp_price)
                    ex = True
            else:
                if high >= self.sl_price:
                    self.broker.current_price = self.sl_price
                    self.broker.close_position()
                    self._log("SL", self.sl_price)
                    ex = True
                elif low <= self.tp_price:
                    self.broker.current_price = self.tp_price
                    self.broker.close_position()
                    self._log("TP", self.tp_price)
                    ex = True

            self.broker.current_price = original
            if ex:
                self._reset_trade_state()
                return

            self.bars_held += 1
            if self.bars_held >= self.max_bars_hold:
                self._log("TIME", close, f"bars={self.bars_held}")
                self.broker.close_position()
                self._reset_trade_state()
                return

        # --- Signals ---
        if self.broker.has_open_position():
            return

        trend_up = ema9 > ema21 > ema50
        trend_down = ema9 < ema21 < ema50
        adx_ok = adx > self.adx_threshold

        b = self.zone_buffer
        in_zone_long = (close <= ema9 * (1.0 + b) and close >= ema21 * (1.0 - b))
        in_zone_short = (close >= ema9 * (1.0 - b) and close <= ema21 * (1.0 + b))

        long_sig = (trend_up and in_zone_long and adx_ok and
                    pdi > mdi and 35.0 < rsi < 65.0)
        short_sig = (trend_down and in_zone_short and adx_ok and
                     mdi > pdi and 35.0 < rsi < 65.0)

        if long_sig:
            sl_distance = self.atr_mult * atr
            if self.broker.buy(size=self.position_size):
                self.entry_price = close
                self.sl_price = close - sl_distance
                self.tp_price = close * (1.0 + self.tp_pct)
                self.position_side = 'long'
                self.bars_held = 0
                sl_pct = sl_distance / close * 100
                self._log("LONG", close,
                          f"SL={self.sl_price:.0f}(-{sl_pct:.2f}%) TP={self.tp_price:.0f} "
                          f"E9={ema9:.0f} E21={ema21:.0f} "
                          f"ADX={adx:.1f} ATR={atr:.0f} RSI={rsi:.1f}")

        elif short_sig:
            sl_distance = self.atr_mult * atr
            if self.broker.sell(size=self.position_size):
                self.entry_price = close
                self.sl_price = close + sl_distance
                self.tp_price = close * (1.0 - self.tp_pct)
                self.position_side = 'short'
                self.bars_held = 0
                sl_pct = sl_distance / close * 100
                self._log("SHORT", close,
                          f"SL={self.sl_price:.0f}(+{sl_pct:.2f}%) TP={self.tp_price:.0f} "
                          f"E9={ema9:.0f} E21={ema21:.0f} "
                          f"ADX={adx:.1f} ATR={atr:.0f} RSI={rsi:.1f}")
