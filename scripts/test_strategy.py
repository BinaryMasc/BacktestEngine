from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.tick_count = 0

    def update(self, current_candle):
        self.tick_count += 1
        close_price = current_candle['close']
        
        # Simple test strategy: queue a buy after the 2nd candle and a close
        # after the 5th. The broker fills each order at the following open.
        if self.tick_count == 2 and not self.broker.has_open_position():
            print(f"[Strategy] Queuing buy after close {close_price}")
            self.broker.buy(size=1.0)
            
        elif self.tick_count == 5 and self.broker.has_open_position():
            print(f"[Strategy] Queuing close after close {close_price}")
            self.broker.close_position()
