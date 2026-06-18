class Position:
    def __init__(self, side, size, entry_price, entry_time):
        self.side = side  # 'long' or 'short'
        self.size = size
        self.entry_price = entry_price
        self.entry_time = entry_time

class Broker:
    def __init__(self, initial_balance=10000.0, leverage=1.0):
        self.initial_balance = initial_balance
        self.cash = initial_balance
        self.leverage = leverage
        self.position = None
        self.trade_history = []
        self.current_price = 0.0
        self.current_time = None

    def update_price(self, price, time):
        """Called by the engine on every new tick/candle to keep the broker updated."""
        self.current_price = price
        self.current_time = time

    def buy(self, size=1.0):
        """Opens a long position or closes a short to go long."""
        if self.position and self.position.side == 'short':
            self.close_position()
            
        if not self.position:
            cost = size * self.current_price
            margin_required = cost / self.leverage
            if margin_required > self.cash:
                print(f"Warning: Insufficient margin to buy {size} at {self.current_price} (Required: {margin_required}, Available: {self.cash})")
                return False
                
            self.position = Position('long', size, self.current_price, self.current_time)
            # Cash isn't deducted completely in a margin account, but for simplicity in a cash account:
            # We'll just track the PnL when closed. Alternatively, deduct cost and add back later.
            # Here, we'll treat cash as "free margin" and simply track the PnL upon close.
            return True
        return False

    def sell(self, size=1.0):
        """Opens a short position or closes a long to go short."""
        if self.position and self.position.side == 'long':
            self.close_position()
            
        if not self.position:
            # Assuming we allow shorting up to margin limit
            cost = size * self.current_price
            margin_required = cost / self.leverage
            if margin_required > self.cash:
                print(f"Warning: Insufficient margin to short {size} at {self.current_price} (Required: {margin_required}, Available: {self.cash})")
                return False
                
            self.position = Position('short', size, self.current_price, self.current_time)
            return True
        return False

    def close_position(self):
        """Closes the current position and realizes PnL."""
        if not self.position:
            return

        exit_price = self.current_price
        
        if self.position.side == 'long':
            pnl = (exit_price - self.position.entry_price) * self.position.size
        else: # short
            pnl = (self.position.entry_price - exit_price) * self.position.size

        self.cash += pnl
        
        trade_record = {
            'side': self.position.side,
            'size': self.position.size,
            'entry_time': self.position.entry_time,
            'entry_price': self.position.entry_price,
            'exit_time': self.current_time,
            'exit_price': exit_price,
            'pnl': pnl,
            'balance_after': self.cash
        }
        self.trade_history.append(trade_record)
        self.position = None

    def has_open_position(self):
        return self.position is not None

    @property
    def current_balance(self):
        """Returns cash + unrealized PnL."""
        if not self.position:
            return self.cash
            
        if self.position.side == 'long':
            unrealized_pnl = (self.current_price - self.position.entry_price) * self.position.size
        else:
            unrealized_pnl = (self.position.entry_price - self.current_price) * self.position.size
            
        return self.cash + unrealized_pnl
