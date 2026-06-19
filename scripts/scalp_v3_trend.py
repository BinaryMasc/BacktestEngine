"""
Scalp Strategy v3: Trend-Pullback with Fixed Sizing
Key fixes from v1/v2 analysis:
- Fixed position size (not risk-based) to control commission drag
  With 500x leverage: 1 BTC notional=$95K, margin=$190, friction=$57 (30%)
- Larger TP (0.25%) vs SL (0.1%) for favorable risk/reward after costs
- Clear trend filter (EMA cross + ADX) - only trade with the trend
- Entry on pullback to EMA within trend
- Exit on TP hit OR trend reversal signal
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        # Trend parameters
        self.fast_ema = 10
        self.slow_ema = 30
        self.adx_period = 14
        self.min_adx = 22              # need trending market

        # Trade parameters
        self.fixed_size = 1.5          # BTC (fixed to control commissions)
        self.tp_pct = 0.0025           # 0.25% take profit
        self.sl_pct = 0.0010           # 0.10% stop loss
        self.cooldown = 3
        
        # Pullback: price must be within this % of fast EMA
        self.pullback_zone = 0.0008    # 0.08%

        # State
        self.closes = deque(maxlen=max(self.slow_ema, self.adx_period+1))
        self.highs = deque(maxlen=self.adx_period)
        self.lows = deque(maxlen=self.adx_period)
        self.tr_vals = deque(maxlen=self.adx_period)
        self.dm_plus = deque(maxlen=self.adx_period)
        self.dm_minus = deque(maxlen=self.adx_period)
        
        self.cooldown_counter = 0
        self.entry_price = 0
        self.trend = 0                 # 1=up, -1=down, 0=neutral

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

    def compute_adx(self):
        if len(self.tr_vals) < self.adx_period:
            return 0, 0, 0  # adx, di_plus, di_minus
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

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']

        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)

        # Directional movement
        if len(self.closes) >= 2:
            closes_list = list(self.closes)
            prev_close = closes_list[-2]
            prev_high = list(self.highs)[-2] if len(self.highs) >= 2 else high
            prev_low = list(self.lows)[-2] if len(self.lows) >= 2 else low

            up_move = high - prev_high
            down_move = prev_low - low
            self.dm_plus.append(max(up_move, 0))
            self.dm_minus.append(max(down_move, 0))
            self.tr_vals.append(max(high-low, abs(high-prev_close), abs(low-prev_close)))

        # Cooldown
        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1

        # ---- Manage open position ----
        if self.broker.has_open_position():
            pos = self.broker.position
            pnl_pct = (close - self.entry_price) / self.entry_price
            if pos.side == 'short':
                pnl_pct = -pnl_pct

            # TP / SL
            if pnl_pct >= self.tp_pct or pnl_pct <= -self.sl_pct:
                self.broker.close_position()
                self.cooldown_counter = self.cooldown
                return

            # Trend reversal exit: if trend flips against position
            fast_e = self.compute_ema(self.fast_ema)
            slow_e = self.compute_ema(self.slow_ema)
            if fast_e is not None and slow_e is not None:
                new_trend = 1 if fast_e > slow_e else (-1 if fast_e < slow_e else 0)
                if new_trend != 0 and new_trend != self.trend:
                    self.broker.close_position()
                    self.cooldown_counter = self.cooldown
            return

        if self.cooldown_counter > 0:
            return

        # ---- Compute indicators ----
        fast_e = self.compute_ema(self.fast_ema)
        slow_e = self.compute_ema(self.slow_ema)
        adx, di_p, di_m = self.compute_adx()

        if fast_e is None or slow_e is None or adx < self.min_adx:
            return

        # Determine trend
        self.trend = 1 if fast_e > slow_e else (-1 if fast_e < slow_e else 0)
        if self.trend == 0:
            return

        # Additional: ADX direction must match trend
        if self.trend == 1 and di_p <= di_m:
            return  # uptrend but bears are stronger — wait
        if self.trend == -1 and di_m <= di_p:
            return  # downtrend but bulls are stronger — wait

        # Pullback entry: price near fast EMA, in trend direction
        dist_to_fast = abs(close - fast_e) / close

        if dist_to_fast > self.pullback_zone:
            return  # not in pullback zone

        # Long: uptrend, price near fast EMA (pulled back), price > slow EMA
        if self.trend == 1 and close > slow_e:
            self.entry_price = close
            self.broker.buy(size=self.fixed_size)

        # Short: downtrend, price near fast EMA (rallied), price < slow EMA
        elif self.trend == -1 and close < slow_e:
            self.entry_price = close
            self.broker.sell(size=self.fixed_size)
