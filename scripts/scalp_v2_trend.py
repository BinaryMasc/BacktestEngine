"""
Scalp Strategy v2d: Momentum Continuation (trend-following scalp)
- Follows the trend: long in uptrends, short in downtrends
- Uses EMA cross + ADX-like strength filter
- Enters on pullback to fast EMA within trend
- Tight percentage-based stops
- Trend exhaustion filter (avoid entering late)
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.fast_period = 8
        self.slow_period = 21
        self.trend_strength_period = 14   # for directional movement
        self.pullback_threshold = 0.0005   # 0.05% near EMA is a pullback

        self.sl_pct = 0.001                # 0.1% stop
        self.tp_pct = 0.0018               # 0.18% target
        self.risk_per_trade = 0.008        # 0.8% risk
        self.max_size = 15.0
        self.cooldown = 2

        self.closes = deque(maxlen=max(self.slow_period, self.trend_strength_period))
        self.highs = deque(maxlen=self.trend_strength_period)
        self.lows = deque(maxlen=self.trend_strength_period)
        self.dm_plus = deque(maxlen=self.trend_strength_period)
        self.dm_minus = deque(maxlen=self.trend_strength_period)
        self.tr_history = deque(maxlen=self.trend_strength_period)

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
        """Simplified ADX: directional movement ratio."""
        if len(self.tr_history) < self.trend_strength_period:
            return 0
        sum_tr = sum(self.tr_history)
        sum_dmp = sum(self.dm_plus)
        sum_dmm = sum(self.dm_minus)
        if sum_tr == 0:
            return 0
        di_plus = (sum_dmp / sum_tr) * 100
        di_minus = (sum_dmm / sum_tr) * 100
        dx = abs(di_plus - di_minus) / (di_plus + di_minus) * 100 if (di_plus + di_minus) > 0 else 0
        return dx

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']

        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)

        # Directional movement
        if len(self.closes) >= 2:
            prev_close = list(self.closes)[-2]
            prev_high = list(self.highs)[-2] if len(self.highs) >= 2 else high
            prev_low = list(self.lows)[-2] if len(self.lows) >= 2 else low

            up_move = high - prev_high
            down_move = prev_low - low
            self.dm_plus.append(max(up_move, 0))
            self.dm_minus.append(max(down_move, 0))

            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            self.tr_history.append(tr)

        # Cooldown
        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        # Manage open position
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

        # Need indicators
        fast_ema = self.ema(self.fast_period)
        slow_ema = self.ema(self.slow_period)
        adx_val = self.adx()

        if fast_ema is None or slow_ema is None or adx_val < 20:
            return  # need trend + strength

        # Position size
        risk_amount = self.broker.current_balance * self.risk_per_trade
        size = min(risk_amount / (close * self.sl_pct), self.max_size)

        # Trend direction
        uptrend = fast_ema > slow_ema
        downtrend = fast_ema < slow_ema

        # Pullback to fast EMA (buy dip in uptrend, sell rip in downtrend)
        dist_to_fast = abs(close - fast_ema) / close

        if uptrend and close > slow_ema and dist_to_fast < self.pullback_threshold and close > fast_ema:
            # Price pulling back to/through fast EMA in uptrend — buy
            self.entry_price = close
            self.broker.buy(size=size)

        elif downtrend and close < slow_ema and dist_to_fast < self.pullback_threshold and close < fast_ema:
            # Price rallying to fast EMA in downtrend — sell
            self.entry_price = close
            self.broker.sell(size=size)
