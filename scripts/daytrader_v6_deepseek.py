"""
DayTrader v6 — Pullback Entry in EMA Zone (LONG + SHORT)
M15 BTC/USDT. 500x leverage, 0.02% comm, 0.01% slippage.

CONCEPT: Don't chase trends. Wait for pullbacks INTO the fast/slow EMA zone,
then enter in trend direction. This is a classic "buy the dip / sell the rip"
pattern — high probability because you're entering near value, not at extremes.

LONG filters:
  1. EMA9 > EMA21 > EMA50          — established uptrend
  2. EMA21 <= close <= EMA9        — price pulled back into EMA zone
  3. ADX(14) > 20                  — at least some trend
  4. RSI(14) 40-55                 — not overbought (pulled back)
  5. Volume > 1.0 × avg20          — normal volume

SHORT filters:
  1. EMA9 < EMA21 < EMA50          — established downtrend
  2. EMA21 >= close >= EMA9        — price ripped up into EMA zone
  3. ADX(14) > 20
  4. RSI(14) 45-60                 — not oversold (ripped up)
  5. Volume > 1.0 × avg20

Exit:
  - TP: ± 0.45%  (~1.7:1 R:R vs 0.27% SL)
  - SL: ∓ 0.27%
  - Time: after 12 bars
  - Zone exit: close moves outside EMA zone (close > EMA9 for longs, close < EMA9 for shorts)

Fixes from v5: entry logic completely changed — BUY PULLBACKS, not trend continuation.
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

        self.tp_pct = 0.0045    # 0.45%
        self.sl_pct = 0.0027    # 0.27%
        self.adx_threshold = 20.0
        self.vol_factor = 1.0

        self.position_size = 1.0
        self.max_bars_hold = 12

        # --- Buffers ---
        self.closes = []
        self.highs = []
        self.lows = []
        self.volumes = []

        # --- Trade state ---
        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.position_side = None
        self.bars_held = 0

    # ── Indicator math ──────────────────────────────────────────────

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

    # ── Helpers ─────────────────────────────────────────────────────

    def _reset_trade_state(self):
        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.position_side = None
        self.bars_held = 0

    @staticmethod
    def _log(label, price, extra=""):
        msg = f"[v6] {label} @ {price:.2f}"
        if extra:
            msg += f" | {extra}"
        print(msg)

    # ── Core update ─────────────────────────────────────────────────

    def update(self, current_candle):
        close = float(current_candle['close'])
        high = float(current_candle['high'])
        low = float(current_candle['low'])
        volume = float(current_candle.get('volume', 0))

        # --- Accumulate + trim ---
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

        # --- Compute indicators ---
        ema9 = self._ema(self.closes, self.fast_period)
        ema21 = self._ema(self.closes, self.slow_period)
        ema50 = self._ema(self.closes, self.trend_period)
        rsi = self._rsi(self.closes, self.rsi_period)
        adx, pdi, mdi = self._adx_di(self.highs, self.lows, self.closes, self.adx_period)
        avg_vol = self._ema(self.volumes, self.vol_period)

        if any(v is None for v in [ema9, ema21, ema50, rsi, adx, avg_vol]):
            return

        # --- Intra-candle bracket checks ---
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

            # Time exit
            self.bars_held += 1
            if self.bars_held >= self.max_bars_hold:
                self._log("TIME", close, f"bars={self.bars_held}")
                self.broker.close_position()
                self._reset_trade_state()
                return

            # Zone exit: price leaves EMA zone
            if self.position_side == 'long' and close > ema9:
                self._log("ZONE↑", close, "price left EMA zone upward")
                self.broker.close_position()
                self._reset_trade_state()
                return
            if self.position_side == 'short' and close < ema9:
                self._log("ZONE↓", close, "price left EMA zone downward")
                self.broker.close_position()
                self._reset_trade_state()
                return

        # --- Signal logic ---
        if self.broker.has_open_position():
            return

        # LONG: uptrend + price pulled back into EMA9 ↔ EMA21 zone
        trend_up = ema9 > ema21 > ema50
        in_zone_long = ema21 <= close <= ema9
        adx_ok = adx > self.adx_threshold
        vol_ok = volume > avg_vol * self.vol_factor
        rsi_ok_long = 40.0 < rsi < 55.0

        long_signal = (trend_up and in_zone_long and adx_ok and
                       vol_ok and rsi_ok_long)

        # SHORT: downtrend + price rips into EMA9 ↔ EMA21 zone
        trend_down = ema9 < ema21 < ema50
        in_zone_short = ema21 >= close >= ema9
        rsi_ok_short = 45.0 < rsi < 60.0

        short_signal = (trend_down and in_zone_short and adx_ok and
                        vol_ok and rsi_ok_short)

        # --- Entries ---
        tp_d = self.tp_pct
        sl_d = self.sl_pct

        if long_signal:
            if self.broker.buy(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 - sl_d)
                self.tp_price = close * (1.0 + tp_d)
                self.position_side = 'long'
                self.bars_held = 0
                self._log("LONG", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"E9={ema9:.0f} E21={ema21:.0f} "
                          f"ADX={adx:.1f} RSI={rsi:.1f}")

        elif short_signal:
            if self.broker.sell(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 + sl_d)
                self.tp_price = close * (1.0 - tp_d)
                self.position_side = 'short'
                self.bars_held = 0
                self._log("SHORT", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"E9={ema9:.0f} E21={ema21:.0f} "
                          f"ADX={adx:.1f} RSI={rsi:.1f}")
