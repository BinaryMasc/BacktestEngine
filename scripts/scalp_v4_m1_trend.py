"""
Scalp Strategy v4: M1 Trend-Pullback Ultra-Selective
- Uses M1 timeframe for faster reaction (less gapping risk)
- EXTREMELY selective: ADX > 25, strong trend alignment
- Pullback entry with volume confirmation
- Ultra-small fixed size: 0.5 BTC to minimize commission drag
- 0.2% TP, 0.08% SL (tight, achievable on M1)
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        # Trend
        self.fast_ema = 12
        self.slow_ema = 35
        self.adx_period = 14
        self.min_adx = 25

        # Volume
        self.vol_window = 30
        self.vol_mult = 1.5             # volume must be elevated

        # Trade
        self.fixed_size = 0.5           # BTC (small)
        self.tp_pct = 0.0020            # 0.20%
        self.sl_pct = 0.0008            # 0.08%
        self.cooldown = 5
        self.pullback_dist = 0.0004     # 0.04% from fast EMA

        # State
        self.closes = deque(maxlen=max(self.slow_ema, self.adx_period+1))
        self.highs = deque(maxlen=self.adx_period)
        self.lows = deque(maxlen=self.adx_period)
        self.volumes = deque(maxlen=self.vol_window)
        self.tr_vals = deque(maxlen=self.adx_period)
        self.dm_plus = deque(maxlen=self.adx_period)
        self.dm_minus = deque(maxlen=self.adx_period)

        self.cooldown_counter = 0
        self.entry_price = 0
        self.trend = 0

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
        sum_tr = sum(self.tr_vals)
        sum_dmp = sum(self.dm_plus)
        sum_dmm = sum(self.dm_minus)
        if sum_tr == 0:
            return 0, 0, 0
        di_p = (sum_dmp / sum_tr) * 100
        di_m = (sum_dmm / sum_tr) * 100
        denom = di_p + di_m
        dx = abs(di_p - di_m) / denom * 100 if denom > 0 else 0
        return dx, di_p, di_m

    def median_vol(self):
        if len(self.volumes) < 5:
            return 0
        return sorted(self.volumes)[len(self.volumes)//2]

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']
        volume = candle['volume']

        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)
        self.volumes.append(volume)

        if len(self.closes) >= 2:
            closes_l = list(self.closes)
            prev_c = closes_l[-2]
            prev_h = list(self.highs)[-2] if len(self.highs)>=2 else high
            prev_l = list(self.lows)[-2] if len(self.lows)>=2 else low
            self.dm_plus.append(max(high-prev_h, 0))
            self.dm_minus.append(max(prev_l-low, 0))
            self.tr_vals.append(max(high-low, abs(high-prev_c), abs(low-prev_c)))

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

        if self.cooldown_counter > 0:
            return

        fast_e = self.ema(self.fast_ema)
        slow_e = self.ema(self.slow_ema)
        adx, di_p, di_m = self.adx_di()

        if fast_e is None or slow_e is None or adx < self.min_adx:
            return

        self.trend = 1 if fast_e > slow_e else (-1 if fast_e < slow_e else 0)
        if self.trend == 0:
            return

        # DI must confirm trend
        if self.trend == 1 and di_p <= di_m:
            return
        if self.trend == -1 and di_m <= di_p:
            return

        # Volume confirmation
        med_v = self.median_vol()
        if med_v > 0 and volume < med_v * self.vol_mult:
            return

        # Pullback zone check
        dist = abs(close - fast_e) / close
        if dist > self.pullback_dist:
            return

        # Enter
        if self.trend == 1 and close > slow_e:
            self.entry_price = close
            self.broker.buy(size=self.fixed_size)
        elif self.trend == -1 and close < slow_e:
            self.entry_price = close
            self.broker.sell(size=self.fixed_size)
