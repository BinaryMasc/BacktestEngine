"""
DayTrader v9g — Pullback + Trailing Stop (LONG + SHORT)
M30 BTC/USDT. 500x leverage, 0.02% comm, 0.01% slippage.

Same entry as v9e. Once TP is 50% reached, trail SL to lock in profit.
Trail kicks in at 0.30% profit (half of 0.60% TP), trailing at 0.25% distance.

LONG:
  1. EMA9 > EMA21 > EMA50
  2. Close <= EMA9*1.005 AND close >= EMA21*0.995
  3. ADX(14) > 22, DI+ > DI-, RSI 38-58

SHORT:
  1. EMA9 < EMA21 < EMA50
  2. Close >= EMA9*0.995 AND close <= EMA21*1.005
  3. ADX(14) > 22, DI- > DI+, RSI 38-58

Exit:
  - Fixed TP 0.60%, initial SL 0.20%, Time 12 bars
  - Trailing SL activated when unrealized profit > 0.30%
  - Trail distance: 0.25% from current price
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
        self.sl_pct = 0.0020
        self.trail_activate = 0.0030   # start trailing at 0.30% profit
        self.trail_distance = 0.0025   # trail 0.25% behind
        self.adx_threshold = 22.0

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
        self.trail_active = False
        self.highest_since_entry = None  # for long
        self.lowest_since_entry = None   # for short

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

    def _reset_trade_state(self):
        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.position_side = None
        self.bars_held = 0
        self.trail_active = False
        self.highest_since_entry = None
        self.lowest_since_entry = None

    @staticmethod
    def _log(label, price, extra=""):
        msg = f"[v9g] {label} @ {price:.2f}"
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
        adx, pdi, mdi = self._adx_di(self.highs, self.lows, self.closes, self.adx_period)

        if any(v is None for v in [ema9, ema21, ema50, rsi, adx, pdi, mdi]):
            return

        # --- Bracket checks with trailing stop ---
        if self.broker.has_open_position() and self.entry_price is not None:
            original = self.broker.current_price

            # Update highest/lowest for trail
            if self.position_side == 'long':
                if self.highest_since_entry is None or high > self.highest_since_entry:
                    self.highest_since_entry = high
                # Check if trail should activate
                unrealized = self.highest_since_entry - self.entry_price
                if unrealized / self.entry_price >= self.trail_activate:
                    self.trail_active = True
                # If trailing, move SL up
                if self.trail_active:
                    trail_sl = self.highest_since_entry * (1.0 - self.trail_distance)
                    if trail_sl > self.sl_price:
                        self.sl_price = trail_sl
            else:
                if self.lowest_since_entry is None or low < self.lowest_since_entry:
                    self.lowest_since_entry = low
                unrealized = self.entry_price - self.lowest_since_entry
                if unrealized / self.entry_price >= self.trail_activate:
                    self.trail_active = True
                if self.trail_active:
                    trail_sl = self.lowest_since_entry * (1.0 + self.trail_distance)
                    if trail_sl < self.sl_price:
                        self.sl_price = trail_sl

            ex = False
            exit_label = None
            exit_price = None

            if self.position_side == 'long':
                if low <= self.sl_price:
                    exit_label, exit_price = "SL", self.sl_price
                    self.broker.current_price = self.sl_price
                    ex = True
                elif high >= self.tp_price:
                    exit_label, exit_price = "TP", self.tp_price
                    self.broker.current_price = self.tp_price
                    ex = True
            else:
                if high >= self.sl_price:
                    exit_label, exit_price = "SL", self.sl_price
                    self.broker.current_price = self.sl_price
                    ex = True
                elif low <= self.tp_price:
                    exit_label, exit_price = "TP", self.tp_price
                    self.broker.current_price = self.tp_price
                    ex = True

            if ex:
                self.broker.close_position()
                extra = ""
                if self.trail_active:
                    extra = "trail"
                self._log(exit_label, exit_price, extra)
                self.broker.current_price = original
                self._reset_trade_state()
                return

            self.broker.current_price = original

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

        in_zone_long = (close <= ema9 * 1.005 and close >= ema21 * 0.995)
        in_zone_short = (close >= ema9 * 0.995 and close <= ema21 * 1.005)

        long_sig = (trend_up and in_zone_long and adx_ok and
                    pdi > mdi and 38.0 < rsi < 58.0)
        short_sig = (trend_down and in_zone_short and adx_ok and
                     mdi > pdi and 38.0 < rsi < 58.0)

        if long_sig:
            if self.broker.buy(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 - self.sl_pct)
                self.tp_price = close * (1.0 + self.tp_pct)
                self.position_side = 'long'
                self.bars_held = 0
                self.trail_active = False
                self.highest_since_entry = close
                self.lowest_since_entry = None
                self._log("LONG", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"E9={ema9:.0f} E21={ema21:.0f} "
                          f"ADX={adx:.1f} DI+={pdi:.0f} RSI={rsi:.1f}")

        elif short_sig:
            if self.broker.sell(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 + self.sl_pct)
                self.tp_price = close * (1.0 - self.tp_pct)
                self.position_side = 'short'
                self.bars_held = 0
                self.trail_active = False
                self.lowest_since_entry = close
                self.highest_since_entry = None
                self._log("SHORT", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"E9={ema9:.0f} E21={ema21:.0f} "
                          f"ADX={adx:.1f} DI-={mdi:.0f} RSI={rsi:.1f}")
