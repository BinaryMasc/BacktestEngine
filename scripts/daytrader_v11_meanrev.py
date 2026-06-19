"""
DayTrader v11 — Mean Reversion (LONG + SHORT)
M15/M30 BTC/USDT. 500x leverage, 0.02% comm, 0.01% slippage.

Concept: Price stretched too far from EMA50 — revert back to the mean.
Bollinger-style: use std dev bands. Enter when price hits band + RSI confirms extreme.
Exit at the mean (EMA50) or TP/SL whichever hits first.

LONG:
  1. Close below EMA50 - 2.0 * std_dev              — oversold vs mean
  2. RSI(14) < 30                                    — momentum oversold
  3. Close > previous close                          — starting to revert (candle turning up)

SHORT:
  1. Close above EMA50 + 2.0 * std_dev               — overbought vs mean
  2. RSI(14) > 70                                    — momentum overbought
  3. Close < previous close                          — starting to revert (candle turning down)

Exit: TP at EMA50 (the mean), SL 0.20% beyond entry, Time 24 bars.
Tighter SL since mean reversion should be quick — if it keeps going, cut it.
"""

from strategies.base import BaseStrategy
import math


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)

        self.mean_period = 50
        self.rsi_period = 14
        self.std_mult = 2.0

        self.sl_pct = 0.0020         # 0.20% hard SL
        self.tp_pct = 0.0100         # 1.00% cap TP (in case mean is far)
        self.rsi_oversold = 30.0
        self.rsi_overbought = 70.0

        self.position_size = 1.0
        self.max_bars_hold = 24       # longer hold for mean reversion

        self.closes = []

        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.mean_target = None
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
    def _std(values, mean):
        if len(values) < 2:
            return 0.0
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        return math.sqrt(variance)

    def _reset_trade_state(self):
        self.entry_price = None
        self.sl_price = None
        self.tp_price = None
        self.mean_target = None
        self.position_side = None
        self.bars_held = 0

    @staticmethod
    def _log(label, price, extra=""):
        msg = f"[v11] {label} @ {price:.2f}"
        if extra:
            msg += f" | {extra}"
        print(msg)

    def update(self, current_candle):
        close = float(current_candle['close'])
        high = float(current_candle['high'])
        low = float(current_candle['low'])

        self.closes.append(close)

        MAXH = 200
        if len(self.closes) > MAXH:
            self.closes = self.closes[-MAXH:]

        ema50 = self._ema(self.closes, self.mean_period)
        rsi = self._rsi(self.closes, self.rsi_period)

        if ema50 is None or rsi is None:
            return

        # Std dev of closes around EMA50
        if len(self.closes) >= self.mean_period:
            recent = self.closes[-self.mean_period:]
            std_dev = self._std(recent, ema50)
        else:
            return

        lower_band = ema50 - self.std_mult * std_dev
        upper_band = ema50 + self.std_mult * std_dev

        # --- Bracket checks ---
        if self.broker.has_open_position() and self.entry_price is not None:
            original = self.broker.current_price
            ex = False

            if self.position_side == 'long':
                # TP: mean target or cap, whichever is lower
                tp_eff = min(self.tp_price, self.mean_target) if self.mean_target else self.tp_price
                if low <= self.sl_price:
                    self.broker.current_price = self.sl_price
                    self.broker.close_position()
                    self._log("SL", self.sl_price)
                    ex = True
                elif high >= tp_eff:
                    self.broker.current_price = tp_eff
                    self.broker.close_position()
                    self._log("TP", tp_eff, f"mean={self.mean_target:.0f}" if self.mean_target else "")
                    ex = True
            else:
                tp_eff = max(self.tp_price, self.mean_target) if self.mean_target else self.tp_price
                if high >= self.sl_price:
                    self.broker.current_price = self.sl_price
                    self.broker.close_position()
                    self._log("SL", self.sl_price)
                    ex = True
                elif low <= tp_eff:
                    self.broker.current_price = tp_eff
                    self.broker.close_position()
                    self._log("TP", tp_eff, f"mean={self.mean_target:.0f}" if self.mean_target else "")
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

        prev_close = self.closes[-2] if len(self.closes) >= 2 else close

        # Long: price below lower band, RSI oversold, candle turning up
        oversold = close < lower_band and rsi < self.rsi_oversold
        turning_up = close > prev_close

        # Short: price above upper band, RSI overbought, candle turning down
        overbought = close > upper_band and rsi > self.rsi_overbought
        turning_down = close < prev_close

        if oversold and turning_up:
            if self.broker.buy(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 - self.sl_pct)
                self.tp_price = close * (1.0 + self.tp_pct)
                self.mean_target = ema50
                self.position_side = 'long'
                self.bars_held = 0
                dist_pct = (ema50 - close) / close * 100
                self._log("LONG", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"Mean={ema50:.0f}({dist_pct:+.2f}%) "
                          f"LB={lower_band:.0f} RSI={rsi:.1f}")

        elif overbought and turning_down:
            if self.broker.sell(size=self.position_size):
                self.entry_price = close
                self.sl_price = close * (1.0 + self.sl_pct)
                self.tp_price = close * (1.0 - self.tp_pct)
                self.mean_target = ema50
                self.position_side = 'short'
                self.bars_held = 0
                dist_pct = (close - ema50) / close * 100
                self._log("SHORT", close,
                          f"SL={self.sl_price:.0f} TP={self.tp_price:.0f} "
                          f"Mean={ema50:.0f}({dist_pct:+.2f}%) "
                          f"UB={upper_band:.0f} RSI={rsi:.1f}")
