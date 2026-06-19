"""
Scalp Strategy v2c: Range-Bound Scalper
- Identifies consolidation zones (tight ranges) 
- Trades the range: buy low, sell high within the zone
- Exits immediately on range breakout (protection)
- Very selective: only trade when range is well-defined
- Fixed fractional position sizing, capped
"""
from strategies.base import BaseStrategy
from collections import deque


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.range_period = 15                  # candles to define range
        self.range_confirm_period = 8           # range must hold for this many
        self.max_range_pct = 0.004              # range height <= 0.4% of price
        self.min_range_pct = 0.0008             # range height >= 0.08%
        self.sl_pct = 0.001                     # 0.1% stop loss
        self.tp_pct = 0.0015                    # 0.15% take profit

        self.risk_per_trade = 0.008             # 0.8% max risk
        self.max_size = 20.0                    # cap position size in BTC
        self.min_trades_before_reentry = 3

        self.highs = deque(maxlen=self.range_period)
        self.lows = deque(maxlen=self.range_period)
        self.closes = deque(maxlen=self.range_period)
        self.range_breaks = 0                   # count of range breaks
        
        self.entry_price = 0
        self.range_high = 0
        self.range_low = 0
        self.in_range = False
        self.range_start_idx = 0
        self.candle_count = 0
        self.exit_counter = 0

    def update(self, candle):
        close = candle['close']
        high = candle['high']
        low = candle['low']
        self.candle_count += 1

        self.highs.append(high)
        self.lows.append(low)
        self.closes.append(close)

        # Exit counter
        if self.exit_counter > 0:
            self.exit_counter -= 1

        # Manage open position
        if self.broker.has_open_position():
            pos = self.broker.position
            pnl_pct = (close - self.entry_price) / self.entry_price
            if pos.side == 'short':
                pnl_pct = -pnl_pct

            # Take profit
            if pnl_pct >= self.tp_pct:
                self.broker.close_position()
                self.exit_counter = self.min_trades_before_reentry
                return

            # Stop loss
            if pnl_pct <= -self.sl_pct:
                self.broker.close_position()
                self.exit_counter = self.min_trades_before_reentry
                # Range might be broken, reset
                self.in_range = False
                return

            # Exit if price breaks out of range (protection for range trader)
            if pos.side == 'long' and close < self.range_low:
                self.broker.close_position()
                self.in_range = False
                self.exit_counter = 4
            elif pos.side == 'short' and close > self.range_high:
                self.broker.close_position()
                self.in_range = False
                self.exit_counter = 4
            return

        if self.exit_counter > 0:
            return

        # Need enough data
        if len(self.highs) < self.range_period:
            return

        # Compute range
        range_high = max(self.highs)
        range_low = min(self.lows)
        range_height = range_high - range_low
        range_pct = range_height / close

        # Check if we're in a valid range
        valid_range = (self.min_range_pct <= range_pct <= self.max_range_pct)

        if valid_range and not self.in_range:
            # Confirm range is stable: mid-point hasn't moved much
            mid = (range_high + range_low) / 2
            recent_closes = list(self.closes)[-self.range_confirm_period:]
            extremes_in_range = all(range_low * 0.998 <= c <= range_high * 1.002 for c in recent_closes)
            
            if extremes_in_range:
                self.in_range = True
                self.range_high = range_high
                self.range_low = range_low
                self.range_start_idx = self.candle_count

        if not self.in_range:
            return

        # Update range boundaries (dynamic)
        self.range_high = max(self.range_high, range_high)
        self.range_low = min(self.range_low, range_low)

        # Exit range if it expands too much
        range_height = self.range_high - self.range_low
        if range_height / close > self.max_range_pct * 1.5:
            self.in_range = False
            return

        # Position size
        risk_amount = self.broker.current_balance * self.risk_per_trade
        size = min(risk_amount / (close * self.sl_pct), self.max_size)

        # Trade the range: buy near low, sell near high
        dist_from_low = (close - self.range_low) / range_height
        dist_from_high = (self.range_high - close) / range_height

        # Long: near range low (bottom 25%)
        if dist_from_low < 0.25:
            self.entry_price = close
            self.broker.buy(size=size)

        # Short: near range high (top 25%)
        elif dist_from_high < 0.25:
            self.entry_price = close
            self.broker.sell(size=size)
