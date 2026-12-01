# Title: pullback-example
# Author: Nobody

from collections import deque

from strategies.base import BaseStrategy


class TimedPullback(BaseStrategy):
    """Signal window uses the completed candle's opening label in UTC."""
    ENTRY_HOURS_UTC = frozenset({19, 20, 21})

    def __init__(self, broker):
        super().__init__(broker)
        self.closes = deque(maxlen=self.LOOKBACK_BARS + 1)
        self.bars_in_position = 0

    def update(self, current_candle):
        close = float(current_candle["close"])
        self.closes.append(close)

        if self.broker.has_open_position():
            self.bars_in_position += 1
            if self.bars_in_position >= self.HOLD_BARS and not self.broker.has_pending_order():
                self.broker.close_position()
            return

        self.bars_in_position = 0
        if self.broker.has_pending_order() or len(self.closes) <= self.LOOKBACK_BARS:
            return

        timestamp = current_candle.name
        move = close / self.closes[0] - 1.0
        if timestamp.hour in self.ENTRY_HOURS_UTC and move <= self.RETURN_THRESHOLD:
            self.broker.buy()


class Strategy(TimedPullback):
    """Frozen BTC M5 V5 parameters used in the forward comparison."""

    LOOKBACK_BARS = 12
    RETURN_THRESHOLD = -0.00250
    HOLD_BARS = 18
