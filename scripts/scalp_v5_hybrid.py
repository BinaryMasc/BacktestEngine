"""
Scalp Strategy v5: Hybrid Best-Of
Combines lessons from all previous iterations:
- Trend filter (EMA cross) — only trade with the trend
- ADX strength filter — only strong trends (ADX > 25)
- Volume surge confirmation — conviction entries only
- Tight consolidation breakout — enter when price compresses then breaks
- Fixed position sizing — control commission drag
- Wide TP:narrow SL ratio — overcome costs

Designed for: 50x leverage, 0.02% commission per side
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
        self.min_adx = 25

        # Volume
        self.vol_window = 30
        self.vol_spike_mult = 1.8

        # Consolidation + Breakout
        self.consolidation_period = 10
        self.max_consolidation_pct = 0.003  # 0.3% range = tight

        # Trade params
        self.fixed_size = 1.0             # BTC
        self.tp_pct = 0.0030              # 0.30% take profit
        self.sl_pct = 0.0010              # 0.10% stop loss
        self.cooldown = 4
        self.max_daily_trades = 8
        self.daily_trade_count = 0
        self.last_day = None

        # State
        self.closes = deque(maxlen=max(self.slow_ema_period, self.adx_period+1))
        self.highs = deque(maxlen=max(self.adx_period, self.consolidation_period))
        self.lows = deque(maxlen=max(self.adx_period, self.consolidation_period))
        self.volumes = deque(maxlen=self.vol_window)
        self.tr_vals = deque(maxlen=self.adx_period)
        self.dm_p = deque(maxlen=self.adx_period)
        self.dm_m = deque(maxlen=self.adx_period)

        self.cooldown_counter = 0
        self.entry_price = 0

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

    def adx(self):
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
        ts = candle.name  # pandas Timestamp

        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)
        self.volumes.append(volume)

        if len(self.closes) >= 2:
            cl = list(self.closes)
            prev_c = cl[-2]
            hl = list(self.highs)
            ll = list(self.lows)
            prev_h = hl[-2] if len(hl)>=2 else high
            prev_l = ll[-2] if len(ll)>=2 else low
            self.dm_p.append(max(high-prev_h, 0))
            self.dm_m.append(max(prev_l-low, 0))
            self.tr_vals.append(max(high-low, abs(high-prev_c), abs(low-prev_c)))

        # Daily trade limit
        if hasattr(ts, 'date'):
            day = ts.date()
        else:
            day = ts
        if self.last_day != day:
            self.daily_trade_count = 0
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

        if self.cooldown_counter > 0 or self.daily_trade_count >= self.max_daily_trades:
            return

        # Need data
        if len(self.closes) < max(self.slow_ema_period, self.adx_period, self.consolidation_period):
            return

        # Trend filter
        fast_e = self.ema(self.fast_ema_period)
        slow_e = self.ema(self.slow_ema_period)
        adx_v, di_p, di_m = self.adx()

        if fast_e is None or slow_e is None or adx_v < self.min_adx:
            return

        trend = 1 if fast_e > slow_e else (-1 if fast_e < slow_e else 0)
        if trend == 0:
            return

        # Trend + DI must align
        if trend == 1 and di_p <= di_m:
            return
        if trend == -1 and di_m <= di_p:
            return

        # Volume filter
        med_v = self.median_vol()
        if med_v > 0 and volume < med_v * self.vol_spike_mult:
            return

        # Consolidation check: previous N candles (exclude current)
        prev_h = list(self.highs)[-self.consolidation_period-1:-1]
        prev_l = list(self.lows)[-self.consolidation_period-1:-1]

        if len(prev_h) < self.consolidation_period:
            return

        cons_high = max(prev_h)
        cons_low = min(prev_l)
        cons_range_pct = (cons_high - cons_low) / close

        if cons_range_pct > self.max_consolidation_pct:
            return  # not consolidated enough

        # Breakout from consolidation
        self.daily_trade_count += 1

        if trend == 1 and close > cons_high:
            self.entry_price = close
            self.broker.buy(size=self.fixed_size)

        elif trend == -1 and close < cons_low:
            self.entry_price = close
            self.broker.sell(size=self.fixed_size)
