"""
DayTrader v7 — EMA Crossover Breakout (LONG + SHORT)
M15 BTC/USDT. 500x leverage, 0.02% comm, 0.01% slippage.

CONCEPT: Enter on EMA9↑EMA21 golden/death cross + ADX confirmation.
This gets in early (near trend start) rather than chasing or pullback-waiting.

LONG filters:
  1. EMA9 just crossed ABOVE EMA21    — golden cross (fresh signal)
  2. ADX(14) > 22                     — trend has strength
  3. Volume > 1.2 × avg20             — conviction
  4. RSI(14) > 50                     — bullish momentum
  5. Close > EMA50                    — above long-term MA

SHORT filters:
  1. EMA9 just crossed BELOW EMA21    — death cross
  2. ADX(14) > 22
  3. Volume > 1.2 × avg20
  4. RSI(14) < 50                     — bearish momentum
  5. Close < EMA50                    — below long-term MA

Exit:
  - TP: 0.45%, SL: 0.27% (~1.67:1 R:R)
  - Time: after 12 bars
  - Trend reversal: EMA9 crosses back over EMA21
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
        self.adx_threshold = 22.0
        self.vol_factor = 1.2

        self.position_size = 1.0
        self.max_bars_hold = 12
        self.cooldown_bars = 6  # wait before re-entering after exit

        # --- Buffers ---
        self.closes = []
        self.highs = []
        self.lows = []
        self.volumes = []

        # --- Indicator history (for crossover detection) ---
        self._prev_ema9 = None
        self._prev_ema21 = None

        # --- Trade state ---
        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.position_side = None
        self.bars_held = 0
        self.bars_since_exit = 999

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
        self.bars_since_exit = 0

    @staticmethod
    def _log(label, price, extra=""):
        msg = f"[v7] {label} @ {price:.2f}"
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
            self._prev_ema9 = ema9
            self._prev_ema21 = ema21
            return

        # --- Crossover detection ---
        golden_cross = False
        death_cross = False
        if self._prev_ema9 is not None and self._prev_ema21 is not None:
            golden_cross = (self._prev_ema9 <= self._prev_ema21 and ema9 > ema21)
            death_cross = (self._prev_ema9 >= self._prev_ema21 and ema9 < ema21)
        self._prev_ema9 = ema9
        self._prev_ema21 = ema21

        # Track bars since last exit
        self.bars_since_exit += 1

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

            # Reverse crossover exit
            if self.position_side == 'long' and ema9 < ema21:
                self._log("XOVER", close, "EMA9 ↓ EMA21")
                self.broker.close_position()
                self._reset_trade_state()
                return
            if self.position_side == 'short' and ema9 > ema21:
                self._log("XOVER", close, "EMA9 ↑ EMA21")
                self.broker.close_position()
                self._reset_trade_state()
                return

        # --- Signal logic ---
        if self.broker.has_open_position():
            return

        # Cooldown after exit
        if self.bars_since_exit < self.cooldown_bars:
            return

        adx_ok = adx > self.adx_threshold
        vol_ok = volume > avg_vol * self.vol_factor

        # LONG: golden cross + momentum + above EMA50
        long_signal = (
            golden_cross and adx_ok and vol_ok and
            rsi > 50 and close > ema50
        )

        # SHORT: death cross + momentum + below EMA50
        short_signal = (
            death_cross and adx_ok and vol_ok and
            rsi < 50 and close < ema50
        )

        # --- Entries ---
        if long_signal:
            if self.broker.buy(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 - self.sl_pct)
                self.tp_price = close * (1.0 + self.tp_pct)
                self.position_side = 'long'
                self.bars_held = 0
                self._log("LONG", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"ADX={adx:.1f} RSI={rsi:.1f} vol={volume/avg_vol:.1f}x")

        elif short_signal:
            if self.broker.sell(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 + self.sl_pct)
                self.tp_price = close * (1.0 - self.tp_pct)
                self.position_side = 'short'
                self.bars_held = 0
                self._log("SHORT", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"ADX={adx:.1f} RSI={rsi:.1f} vol={volume/avg_vol:.1f}x")
