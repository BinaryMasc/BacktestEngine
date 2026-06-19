import pandas as pd

class Position:
    def __init__(self, side, size, entry_price, entry_time, pos_id):
        self.id = pos_id
        self.side = side  # 'long' or 'short'
        self.size = size
        self.entry_price = entry_price
        self.entry_time = entry_time
        self.trades = []

def _time_to_unix(t):
    if isinstance(t, pd.Timestamp):
        return int(t.timestamp())
    elif isinstance(t, str):
        return int(pd.to_datetime(t).timestamp())
    elif hasattr(t, "timestamp"):
        return int(t.timestamp())
    return t

class Broker:
    def __init__(self, initial_balance=10000.0, leverage=1.0, slippage=0.0, commission=0.0):
        self.initial_balance = initial_balance
        self.cash = initial_balance
        self.leverage = leverage
        self.slippage = slippage
        self.commission = commission
        self.position = None
        
        self.trade_history = []      # List of finished positions
        self.raw_trades = []         # List of individual trades (entries/exits)
        
        self.current_price = 0.0
        self.current_time = None
        self.trade_counter = 1
        self.pos_counter = 1

    def update_price(self, price, time):
        """Called by the engine on every new tick/candle to keep the broker updated."""
        self.current_price = float(price)
        self.current_time = time

    def _get_unix_time(self):
        return _time_to_unix(self.current_time)

    def _log_trade(self, type_str, price, quantity, pnl, pos_size, entry_price, fee=0.0):
        trade_id = f"trade-{self.trade_counter}"
        self.trade_counter += 1
        trade = {
            "id": trade_id,
            "type": type_str,
            "price": price,
            "time": self._get_unix_time(),
            "quantity": quantity,
            "fee": fee,
            "realizedPnL": pnl,
            "positionSize": pos_size,
            "entryPrice": entry_price,
            "balance": self.cash
        }
        self.raw_trades.append(trade)
        return trade_id

    def buy(self, size=1.0):
        """Opens a long position or closes a short to go long."""
        if self.position and self.position.side == 'short':
            self.close_position()
            
        if not self.position:
            exec_price = self.current_price * (1 + self.slippage)
            cost = size * exec_price
            margin_required = cost / self.leverage
            comm = cost * self.commission
            if margin_required + comm > self.cash:
                print(f"Warning: Insufficient margin to buy {size} at {exec_price} (Required: {margin_required}, Comm: {comm}, Available: {self.cash})")
                return False
                
            self.cash -= comm
            pos_id = f"pos-{self.pos_counter}"
            self.pos_counter += 1
            self.position = Position('long', size, exec_price, self.current_time, pos_id)
            
            trade_id = self._log_trade('buy', exec_price, size, -comm, size, exec_price, fee=comm)
            self.position.trades.append(trade_id)
            return True
        return False

    def sell(self, size=1.0):
        """Opens a short position or closes a long to go short."""
        if self.position and self.position.side == 'long':
            self.close_position()
            
        if not self.position:
            # Assuming we allow shorting up to margin limit
            exec_price = self.current_price * (1 - self.slippage)
            cost = size * exec_price
            margin_required = cost / self.leverage
            comm = cost * self.commission
            if margin_required + comm > self.cash:
                print(f"Warning: Insufficient margin to short {size} at {exec_price} (Required: {margin_required}, Comm: {comm}, Available: {self.cash})")
                return False
                
            self.cash -= comm
            pos_id = f"pos-{self.pos_counter}"
            self.pos_counter += 1
            self.position = Position('short', size, exec_price, self.current_time, pos_id)
            
            trade_id = self._log_trade('sell', exec_price, size, -comm, size, exec_price, fee=comm)
            self.position.trades.append(trade_id)
            return True
        return False

    def close_position(self):
        """Closes the current position and realizes PnL."""
        if not self.position:
            return

        if self.position.side == 'long':
            exit_price = self.current_price * (1 - self.slippage)
            pnl = (exit_price - self.position.entry_price) * self.position.size
            trade_type = 'sell'
        else: # short
            exit_price = self.current_price * (1 + self.slippage)
            pnl = (self.position.entry_price - exit_price) * self.position.size
            trade_type = 'buy'

        comm = exit_price * self.position.size * self.commission
        pnl -= comm

        self.cash += pnl
        trade_id = self._log_trade(trade_type, exit_price, self.position.size, pnl, 0, None, fee=comm)
        self.position.trades.append(trade_id)
        
        finished_pos = {
            "id": self.position.id,
            "type": self.position.side,
            "entryPrice": self.position.entry_price,
            "exitPrice": exit_price,
            "quantity": self.position.size,
            "pnl": pnl,
            "openTime": _time_to_unix(self.position.entry_time),
            "closeTime": self._get_unix_time(),
            "trades": self.position.trades,
            "balance_after": self.cash # Legacy helper for Reporter
        }
        self.trade_history.append(finished_pos)
        self.position = None

    def has_open_position(self):
        return self.position is not None

    @property
    def current_balance(self):
        """Returns cash + unrealized PnL."""
        if not self.position:
            return self.cash
            
        if self.position.side == 'long':
            exit_price = self.current_price * (1 - self.slippage)
            unrealized_pnl = (exit_price - self.position.entry_price) * self.position.size
        else:
            exit_price = self.current_price * (1 + self.slippage)
            unrealized_pnl = (self.position.entry_price - exit_price) * self.position.size
            
        exit_comm = exit_price * self.position.size * self.commission
        return self.cash + unrealized_pnl - exit_comm
