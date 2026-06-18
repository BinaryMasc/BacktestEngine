from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.tick_count = 0

    def update(self, current_candle):
        self.tick_count += 1
        close_price = current_candle['close']
        
        # Simple test strategy: buy on the 2nd candle, close on the 5th
        if self.tick_count == 2 and not self.broker.has_open_position():
            print(f"[Strategy] Buying at {close_price}")
            self.broker.buy(size=1.0)
            
        elif self.tick_count == 5 and self.broker.has_open_position():
            print(f"[Strategy] Closing position at {close_price}")
            self.broker.close_position()
