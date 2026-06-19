"""
DayTrader v7b — Simplified EMA Crossover (LONG + SHORT)
M15 BTC/USDT. 500x leverage, 0.02% comm, 0.01% slippage.

LONG: EMA9 crosses above EMA21 + ADX > 20 + RSI > 50
SHORT: EMA9 crosses below EMA21 + ADX > 20 + RSI < 50

Exit: TP 0.45%, SL 0.27%, Time 12 bars, Reverse crossover
"""

from strategies.base import BaseStrategy


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)

        self.fast_period = 9
        self.slow_period = 21
        self.adx_period = 14
        self.rsi_period = 14

        self.tp_pct = 0.0045
        self.sl_pct = 0.0027
        self.adx_threshold = 20.0

        self.position_size = 1.0
        self.max_bars_hold = 12

        self.closes = []
        self.highs = []
        self.lows = []

        self._prev_ema9 = None
        self._prev_ema21 = None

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
    def _adx(highs, lows, closes, period):
        n = period
        if len(closes) < n * 2:
            return None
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
            return None
        adx_val = sum(dx_list[:n]) / n
        for i in range(n, len(dx_list)):
            adx_val = adx_val * (1 - alpha) + dx_list[i] * alpha
        return adx_val

    def _reset_trade_state(self):
        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.position_side = None
        self.bars_held = 0

    @staticmethod
    def _log(label, price, extra=""):
        msg = f"[v7b] {label} @ {price:.2f}"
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
        rsi = self._rsi(self.closes, self.rsi_period)
        adx = self._adx(self.highs, self.lows, self.closes, self.adx_period)

        if any(v is None for v in [ema9, ema21, rsi, adx]):
            self._prev_ema9 = ema9
            self._prev_ema21 = ema21
            return

        # Crossover detection
        golden = False
        death = False
        if self._prev_ema9 is not None and self._prev_ema21 is not None:
            golden = (self._prev_ema9 <= self._prev_ema21 and ema9 > ema21)
            death = (self._prev_ema9 >= self._prev_ema21 and ema9 < ema21)
        self._prev_ema9 = ema9
        self._prev_ema21 = ema21

        # --- Bracket checks ---
        if self.broker.has_open_position() and self.entry_price is not None:
            original_price = self.broker.current_price
            exited = False

            if self.position_side == 'long':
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
            else:
                if high >= self.sl_price:
                    self.broker.current_price = self.sl_price
                    self.broker.close_position()
                    self._log("SL", self.sl_price)
                    exited = True
                elif low <= self.tp_price:
                    self.broker.current_price = self.tp_price
                    self.broker.close_position()
                    self._log("TP", self.tp_price)
                    exited = True

            self.broker.current_price = original_price
            if exited:
                self._reset_trade_state()
                return

            self.bars_held += 1
            if self.bars_held >= self.max_bars_hold:
                self._log("TIME", close, f"bars={self.bars_held}")
                self.broker.close_position()
                self._reset_trade_state()
                return

            if self.position_side == 'long' and ema9 < ema21:
                self._log("XOVER", close)
                self.broker.close_position()
                self._reset_trade_state()
                return
            if self.position_side == 'short' and ema9 > ema21:
                self._log("XOVER", close)
                self.broker.close_position()
                self._reset_trade_state()
                return

        # --- Signal ---
        if self.broker.has_open_position():
            return

        adx_ok = adx > self.adx_threshold

        if golden and adx_ok and rsi > 50:
            if self.broker.buy(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 - self.sl_pct)
                self.tp_price = close * (1.0 + self.tp_pct)
                self.position_side = 'long'
                self.bars_held = 0
                self._log("LONG", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"ADX={adx:.1f} RSI={rsi:.1f}")

        elif death and adx_ok and rsi < 50:
            if self.broker.sell(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 + self.sl_pct)
                self.tp_price = close * (1.0 - self.tp_pct)
                self.position_side = 'short'
                self.bars_held = 0
                self._log("SHORT", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"ADX={adx:.1f} RSI={rsi:.1f}")
