"""
Scalp Strategy v3c: Volume-Confirmed Breakout with Fixed Sizing
- Breakout from consolidation on volume surge
- Only enters when volume > 2x recent median (high conviction)
- Fixed position size for commission control
- Trend filter: only trade breakouts in ADX-confirmed direction
- Wide TP (0.25%), tight SL (0.1%)
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        # Volume
        self.vol_window = 50
        self.vol_spike_mult = 2.0

        # Breakout
        self.lookback = 15
        self.min_range_pct = 0.001     # consolidation range > 0.1%

        # Trend
        self.trend_ema_fast = 10
        self.trend_ema_slow = 30

        # Trade
        self.fixed_size = 1.5          # BTC
        self.tp_pct = 0.0025           # 0.25%
        self.sl_pct = 0.0010           # 0.10%
        self.cooldown = 3

        # State
        self.volumes = deque(maxlen=self.vol_window)
        self.highs = deque(maxlen=self.lookback)
        self.lows = deque(maxlen=self.lookback)
        self.closes = deque(maxlen=max(self.trend_ema_slow, self.lookback))
        
        self.cooldown_counter = 0
        self.entry_price = 0

    def compute_ema(self, period):
        closes = list(self.closes)
        if len(closes) < period:
            return None
        subset = closes[-period:]
        k = 2.0 / (period + 1)
        val = subset[0]
        for p in subset[1:]:
            val = p * k + val * (1 - k)
        return val

    def median_vol(self):
        if len(self.volumes) < 10:
            return 0
        return sorted(self.volumes)[len(self.volumes) // 2]

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']
        volume = candle['volume']

        self.volumes.append(volume)
        self.highs.append(high)
        self.lows.append(low)
        self.closes.append(close)

        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        # ---- Manage open position ----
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

        # Need enough data
        if len(self.closes) < max(self.trend_ema_slow, self.lookback):
            return

        # Volume spike check
        med_v = self.median_vol()
        if med_v == 0 or volume < med_v * self.vol_spike_mult:
            return

        # Consolidation check: range must be tight
        recent_high = max(list(self.highs)[:-1])  # exclude current candle
        recent_low = min(list(self.lows)[:-1])
        range_pct = (recent_high - recent_low) / close
        
        if range_pct < self.min_range_pct:
            return  # not consolidated enough

        # Trend direction
        fast_e = self.compute_ema(self.trend_ema_fast)
        slow_e = self.compute_ema(self.trend_ema_slow)
        if fast_e is None or slow_e is None:
            return

        uptrend = fast_e > slow_e
        downtrend = fast_e < slow_e

        # Breakout: current close breaks recent high/low
        breakout_up = close > recent_high
        breakout_down = close < recent_low

        # Long: uptrend + upside breakout + volume
        if uptrend and breakout_up:
            self.entry_price = close
            self.broker.buy(size=self.fixed_size)

        # Short: downtrend + downside breakout + volume
        elif downtrend and breakout_down:
            self.entry_price = close
            self.broker.sell(size=self.fixed_size)
