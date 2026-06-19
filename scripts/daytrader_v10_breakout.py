"""
DayTrader v10 — Breakout Entry (LONG + SHORT)
M15/M30 BTC/USDT. 500x leverage, 0.02% comm, 0.01% slippage.

Concept: Price breaks above N-bar high/low with volume confirmation and trend filter.
Breakouts in strong trends (ADX>22) with volume spike. Avoid false breakouts in chop.

LONG:
  1. Close > highest high of last 20 bars           — breakout above resistance
  2. Volume > 1.5x 20-bar average                   — conviction
  3. EMA9 > EMA21                                   — short-term uptrend
  4. ADX(14) > 22                                   — trending, not chopping

SHORT:
  1. Close < lowest low of last 20 bars              — breakdown below support
  2. Volume > 1.5x 20-bar average
  3. EMA9 < EMA21                                   — short-term downtrend
  4. ADX(14) > 22

Exit: TP 0.60%, SL 0.20%, Time 12 bars. 3:1 R:R.
"""

from strategies.base import BaseStrategy


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)

        self.lookback = 20
        self.adx_period = 14
        self.fast_period = 9
        self.slow_period = 21

        self.tp_pct = 0.0060
        self.sl_pct = 0.0020
        self.adx_threshold = 22.0
        self.vol_mult = 1.5

        self.position_size = 1.0
        self.max_bars_hold = 12

        self.closes = []
        self.highs = []
        self.lows = []
        self.volumes = []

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

    @staticmethod
    def _log(label, price, extra=""):
        msg = f"[v10] {label} @ {price:.2f}"
        if extra:
            msg += f" | {extra}"
        print(msg)

    def update(self, current_candle):
        close = float(current_candle['close'])
        high = float(current_candle['high'])
        low = float(current_candle['low'])
        volume = float(current_candle.get('volume', 0))

        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)
        self.volumes.append(volume)

        MAXH = 200
        if len(self.closes) > MAXH:
            self.closes = self.closes[-MAXH:]
            self.highs = self.highs[-MAXH:]
            self.lows = self.lows[-MAXH:]
            self.volumes = self.volumes[-MAXH:]

        ema9 = self._ema(self.closes, self.fast_period)
        ema21 = self._ema(self.closes, self.slow_period)
        adx, pdi, mdi = self._adx_di(self.highs, self.lows, self.closes, self.adx_period)

        if any(v is None for v in [ema9, ema21, adx, pdi, mdi]):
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

        # Breakout levels
        n = self.lookback
        if len(self.highs) < n + 1:
            return

        # Use n-1 bars (exclude current) to detect breakout of prior range
        prior_high = max(self.highs[-(n+1):-1])
        prior_low = min(self.lows[-(n+1):-1])

        # Volume confirmation
        avg_vol = sum(self.volumes[-(n+1):-1]) / n if n > 0 else 0

        adx_ok = adx > self.adx_threshold
        vol_ok = volume > avg_vol * self.vol_mult if avg_vol > 0 else True

        # Breakout long: close above prior high + trend + volume + ADX
        long_sig = (close > prior_high and vol_ok and adx_ok and
                    ema9 > ema21 and pdi > mdi)

        # Breakout short: close below prior low + trend + volume + ADX
        short_sig = (close < prior_low and vol_ok and adx_ok and
                     ema9 < ema21 and mdi > pdi)

        if long_sig:
            if self.broker.buy(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 - self.sl_pct)
                self.tp_price = close * (1.0 + self.tp_pct)
                self.position_side = 'long'
                self.bars_held = 0
                self._log("LONG", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"BO={prior_high:.0f} "
                          f"ADX={adx:.1f} DI+={pdi:.0f} Vol={vol_ok}")

        elif short_sig:
            if self.broker.sell(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 + self.sl_pct)
                self.tp_price = close * (1.0 - self.tp_pct)
                self.position_side = 'short'
                self.bars_held = 0
                self._log("SHORT", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"BD={prior_low:.0f} "
                          f"ADX={adx:.1f} DI-={mdi:.0f} Vol={vol_ok}")
