"""
Scalp Strategy v6b: Calibrated Trend-Pullback
Middle ground between v3 (8523 trades, 34% WR) and v6 (0 trades).
- ADX > 24 (was 22 v3, 28 v6)
- Volume > 1.5x median (was 1.2x v3, 2.0x v6)
- DI alignment required but not minimum DI
- Momentum resuming check (close must be above fast EMA for long)
- Daily limit: 12 trades
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.fast_ema_period = 10
        self.slow_ema_period = 30
        self.adx_period = 14
        self.min_adx = 24

        self.vol_window = 50
        self.vol_min_mult = 1.5

        self.pullback_zone = 0.0008    # 0.08% from fast EMA (same as v3)

        self.fixed_size = 1.0          # BTC
        self.tp_pct = 0.0025           # 0.25%
        self.sl_pct = 0.0010           # 0.10%
        self.cooldown = 4
        self.max_daily_trades = 12

        self.closes = deque(maxlen=max(self.slow_ema_period, self.adx_period+1))
        self.highs = deque(maxlen=self.adx_period)
        self.lows = deque(maxlen=self.adx_period)
        self.volumes = deque(maxlen=self.vol_window)
        self.tr_vals = deque(maxlen=self.adx_period)
        self.dm_p = deque(maxlen=self.adx_period)
        self.dm_m = deque(maxlen=self.adx_period)

        self.cooldown_counter = 0
        self.entry_price = 0
        self.daily_trades = 0
        self.last_day = None

    def ema(self, period):
        closes = list(self.closes)
        if len(closes) < period:
            return None
        subset = closes[-period:]
        k = 2.0 / (period + 1)
        val = subset[0]
        for p in subset[1:]:
            val = p * k + val * (1 - k)
        return val

    def adx_di(self):
        if len(self.tr_vals) < self.adx_period:
            return 0, 0, 0
        s_tr = sum(self.tr_vals); s_dmp = sum(self.dm_p); s_dmm = sum(self.dm_m)
        if s_tr == 0: return 0, 0, 0
        di_p = (s_dmp / s_tr) * 100; di_m = (s_dmm / s_tr) * 100
        den = di_p + di_m
        dx = abs(di_p - di_m) / den * 100 if den > 0 else 0
        return dx, di_p, di_m

    def median_vol(self):
        if len(self.volumes) < 10: return 0
        return sorted(self.volumes)[len(self.volumes)//2]

    def update(self, candle):
        close = candle['close']
        high = candle['high']; low = candle['low']
        volume = candle['volume']; ts = candle.name

        self.closes.append(close); self.highs.append(high)
        self.lows.append(low); self.volumes.append(volume)

        if len(self.closes) >= 2:
            cl = list(self.closes)
            hl = list(self.highs); ll = list(self.lows)
            prev_c = cl[-2]
            prev_h = hl[-2] if len(hl)>=2 else high
            prev_l = ll[-2] if len(ll)>=2 else low
            self.dm_p.append(max(high-prev_h, 0)); self.dm_m.append(max(prev_l-low, 0))
            self.tr_vals.append(max(high-low, abs(high-prev_c), abs(low-prev_c)))

        day = ts.date() if hasattr(ts, 'date') else ts
        if self.last_day != day: self.daily_trades = 0; self.last_day = day
        if self.cooldown_counter > 0: self.cooldown_counter -= 1

        # Manage position
        if self.broker.has_open_position():
            pos = self.broker.position
            pnl = (close - self.entry_price) / self.entry_price
            if pos.side == 'short': pnl = -pnl
            if pnl >= self.tp_pct or pnl <= -self.sl_pct:
                self.broker.close_position()
                self.cooldown_counter = self.cooldown
            return

        if self.cooldown_counter > 0 or self.daily_trades >= self.max_daily_trades:
            return
        if len(self.closes) < max(self.slow_ema_period, self.adx_period):
            return

        fast_e = self.ema(self.fast_ema_period)
        slow_e = self.ema(self.slow_ema_period)
        adx_v, di_p, di_m = self.adx_di()
        med_v = self.median_vol()

        if fast_e is None or slow_e is None or adx_v < self.min_adx:
            return

        trend = 1 if fast_e > slow_e else (-1 if fast_e < slow_e else 0)
        if trend == 0: return

        # DI must confirm trend (no minimum DI value)
        if (trend == 1 and di_p <= di_m) or (trend == -1 and di_m <= di_p):
            return

        # Volume elevated
        if med_v > 0 and volume < med_v * self.vol_min_mult:
            return

        # Pullback zone
        if abs(close - fast_e) / close > self.pullback_zone:
            return

        # Momentum resuming
        self.daily_trades += 1

        if trend == 1 and close > fast_e:
            self.entry_price = close
            self.broker.buy(size=self.fixed_size)
        elif trend == -1 and close < fast_e:
            self.entry_price = close
            self.broker.sell(size=self.fixed_size)
