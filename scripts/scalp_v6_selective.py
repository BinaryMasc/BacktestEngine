"""
Scalp Strategy v6: Selective Trend-Pullback
Based on V3 Trend which showed +190% return with zero fees (real edge).
Key fixes:
- STRONGER filters to reduce trades from 8523 → ~500-1000
- Higher ADX threshold (28 instead of 22)
- Volume must be > 2x median (not 1.2x)
- Price must be ABOVE fast EMA after pullback (momentum resuming)
- Minimum distance from slow EMA (trend must be well-established)
- Daily trade limit to prevent overtrading

Target: >43% win rate with 2.5:1 R:R to be profitable after fees at 50x
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        # Trend
        self.fast_ema_period = 10
        self.slow_ema_period = 30
        self.adx_period = 14
        self.min_adx = 28              # was 22 — much stricter

        # Volume
        self.vol_window = 50
        self.vol_min_mult = 2.0        # was 1.2 — much stricter

        # Pullback
        self.pullback_zone = 0.0006    # 0.06% from fast EMA
        self.min_trend_distance = 0.003 # price must be >0.3% from slow EMA

        # Trade
        self.fixed_size = 1.0          # BTC
        self.tp_pct = 0.0025           # 0.25%
        self.sl_pct = 0.0010           # 0.10%
        self.cooldown = 5
        self.max_daily_trades = 6

        # State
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
        s_tr = sum(self.tr_vals)
        s_dmp = sum(self.dm_p)
        s_dmm = sum(self.dm_m)
        if s_tr == 0:
            return 0, 0, 0
        di_p = (s_dmp / s_tr) * 100
        di_m = (s_dmm / s_tr) * 100
        den = di_p + di_m
        dx = abs(di_p - di_m) / den * 100 if den > 0 else 0
        return dx, di_p, di_m

    def median_vol(self):
        if len(self.volumes) < 10:
            return 0
        return sorted(self.volumes)[len(self.volumes)//2]

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']
        volume = candle['volume']
        ts = candle.name

        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)
        self.volumes.append(volume)

        if len(self.closes) >= 2:
            cl = list(self.closes)
            hl = list(self.highs); ll = list(self.lows)
            prev_c = cl[-2]
            prev_h = hl[-2] if len(hl)>=2 else high
            prev_l = ll[-2] if len(ll)>=2 else low
            self.dm_p.append(max(high-prev_h, 0))
            self.dm_m.append(max(prev_l-low, 0))
            self.tr_vals.append(max(high-low, abs(high-prev_c), abs(low-prev_c)))

        # Daily counter
        day = ts.date() if hasattr(ts, 'date') else ts
        if self.last_day != day:
            self.daily_trades = 0
            self.last_day = day

        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        # ---- Manage position ----
        if self.broker.has_open_position():
            pos = self.broker.position
            pnl_pct = (close - self.entry_price) / self.entry_price
            if pos.side == 'short':
                pnl_pct = -pnl_pct
            if pnl_pct >= self.tp_pct or pnl_pct <= -self.sl_pct:
                self.broker.close_position()
                self.cooldown_counter = self.cooldown
            return

        if self.cooldown_counter > 0 or self.daily_trades >= self.max_daily_trades:
            return

        if len(self.closes) < max(self.slow_ema_period, self.adx_period, self.vol_window):
            return

        # Indicators
        fast_e = self.ema(self.fast_ema_period)
        slow_e = self.ema(self.slow_ema_period)
        adx_v, di_p, di_m = self.adx_di()
        med_v = self.median_vol()

        if fast_e is None or slow_e is None or adx_v < self.min_adx:
            return

        trend = 1 if fast_e > slow_e else (-1 if fast_e < slow_e else 0)
        if trend == 0:
            return

        # DI must strongly confirm trend
        if trend == 1 and (di_p <= di_m or di_p < 25):
            return
        if trend == -1 and (di_m <= di_p or di_m < 25):
            return

        # Volume must be elevated
        if med_v > 0 and volume < med_v * self.vol_min_mult:
            return

        # Trend must be well-established (> min_trend_distance from slow EMA)
        trend_dist = abs(close - slow_e) / slow_e
        if trend_dist < self.min_trend_distance:
            return

        # Pullback: price near fast EMA (pulled back TO it)
        dist_to_fast = abs(close - fast_e) / close
        if dist_to_fast > self.pullback_zone:
            return

        # Momentum resuming: for long, close should be ABOVE fast EMA (bounce off)
        # For short, close should be BELOW fast EMA (rejected)
        self.daily_trades += 1

        if trend == 1 and close > fast_e and close > slow_e:
            self.entry_price = close
            self.broker.buy(size=self.fixed_size)

        elif trend == -1 and close < fast_e and close < slow_e:
            self.entry_price = close
            self.broker.sell(size=self.fixed_size)
