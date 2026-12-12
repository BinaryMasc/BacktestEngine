"""A small, deterministic single-position broker for bar-based backtests."""

from dataclasses import dataclass, field
import math

import pandas as pd


def _time_to_unix(value):
    """Convert a pandas/Python timestamp to UTC Unix seconds."""
    if isinstance(value, pd.Timestamp):
        timestamp = value
    else:
        timestamp = pd.Timestamp(value)

    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize("UTC")
    else:
        timestamp = timestamp.tz_convert("UTC")
    seconds = timestamp.timestamp()
    return int(seconds) if seconds.is_integer() else seconds


def _positive_number(value, name):
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a finite number.") from error
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{name} must be a finite number greater than zero.")
    return number


def _rate(value, name):
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a finite rate between 0 and 1.") from error
    if not math.isfinite(number) or not 0 <= number < 1:
        raise ValueError(f"{name} must be a finite rate between 0 (inclusive) and 1 (exclusive).")
    return number


@dataclass
class Position:
    id: str
    side: str
    size: float
    entry_price: float
    entry_time: object
    margin_required: float
    entry_fee: float
    funding_paid: float = 0.0
    realized_gross: float = 0.0     # gross P&L already realised by partial reductions
    exit_fees: float = 0.0          # commissions paid on partial reductions
    resizes: int = 0
    trades: list[str] = field(default_factory=list)


@dataclass
class PendingOrder:
    side: str
    size: float | None
    submitted_time: object
    signal_bar_start: object = None


class Broker:
    """Simulates one net position using next-bar market fills.

    Strategy methods queue an order. The engine fills it at the next candle's
    open, which prevents a strategy from using a candle's close to trade at
    that same close.
    """

    def __init__(self, initial_balance=10000.0, leverage=1.0, slippage=0.0, commission=0.0,
                 entry_equity_fraction=None, maintenance_margin_rate=None):
        self.initial_balance = _positive_number(initial_balance, "initial_balance")
        self.cash = self.initial_balance
        self.leverage = _positive_number(leverage, "leverage")
        self.slippage = _rate(slippage, "slippage")
        self.commission = _rate(commission, "commission")

        self.entry_equity_fraction = (None if entry_equity_fraction is None else
                                      _positive_number(entry_equity_fraction, "entry_equity_fraction"))
        self.maintenance_margin_rate = (None if maintenance_margin_rate is None else
                                        _rate(maintenance_margin_rate, "maintenance_margin_rate"))
        self.peak_entry_leverage = 0.0
        self.liquidations = 0
        self.funding_paid = 0.0
        self.last_funding_rate = None
        self.last_funding_time = None
        self.position = None
        self.pending_order = None
        self.trade_history = []
        self.raw_trades = []
        self.rejected_orders = []

        self.current_price = None
        self.current_time = None
        self.signal_bar_start = None
        self.trade_counter = 1
        self.pos_counter = 1

    def update_price(self, price, time):
        """Mark the account to a valid market price and timestamp."""
        self.current_price = _positive_number(price, "price")
        self.current_time = time

    def apply_funding(self, rate, time=None):
        """Settle one perpetual funding payment at the current price.

        A positive rate moves ``size * price * rate`` from a long to the
        shorts; a negative rate pays the long. The latest rate stays readable
        by the strategy as ``last_funding_rate``. Returns the amount paid.
        """
        rate = float(rate)
        if not math.isfinite(rate):
            raise ValueError("funding rate must be finite.")
        self.last_funding_rate = rate
        self.last_funding_time = self.current_time if time is None else time
        if self.position is None:
            return 0.0
        if self.current_price is None:
            raise RuntimeError("Cannot settle funding without a market price.")
        direction = 1 if self.position.side == "long" else -1
        payment = direction * self.position.size * self.current_price * rate
        self.cash -= payment
        self.position.funding_paid += payment
        self.funding_paid += payment
        return payment

    def _get_unix_time(self):
        if self.current_time is None:
            raise RuntimeError("Cannot trade before the broker has a market timestamp.")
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
            "balance": self.cash,
        }
        self.raw_trades.append(trade)
        return trade_id

    def _reject_order(self, order, reason):
        rejection = {
            "type": order.side,
            "time": _time_to_unix(order.submitted_time),
            "reason": reason,
        }
        if order.size is not None:
            rejection["quantity"] = order.size
        self.rejected_orders.append(rejection)
        print(f"Warning: Order rejected ({reason}).")

    def _queue_order(self, side, size=None):
        if self.current_time is None:
            raise RuntimeError("Orders can only be submitted while processing a candle.")
        if self.pending_order is not None:
            return False
        self.pending_order = PendingOrder(side, size, self.current_time, self.signal_bar_start)
        return True

    def buy(self, size=None):
        """Queue a market buy for the next candle's open.

        When short, the fill first closes the short and then opens a long of
        ``size``. A buy while already long is ignored and returns ``False``.
        """
        if size is not None:
            size = _positive_number(size, "size")
        if self.position and self.position.side == "long":
            return False
        return self._queue_order("buy", size)

    def sell(self, size=None):
        """Queue a market sell for the next candle's open.

        When long, the fill first closes the long and then opens a short of
        ``size``. A sell while already short is ignored and returns ``False``.
        """
        if size is not None:
            size = _positive_number(size, "size")
        if self.position and self.position.side == "short":
            return False
        return self._queue_order("sell", size)

    def resize_position(self, size):
        """Queue a change of the open position to ``size`` base units at the next open.

        Only the difference is traded: an increase is bought (sold, for a
        short) and averaged into the entry price, a decrease realises P&L on
        the part given up. Slippage and commission apply to the difference.
        Returns ``False`` when there is no position or an order is pending.
        """
        size = _positive_number(size, "size")
        if not self.position:
            return False
        return self._queue_order("resize", size)

    def close_position(self):
        """Queue a close for the next candle's open."""
        if not self.position:
            return False
        return self._queue_order("close")

    def execute_pending_order(self):
        """Fill the pending order at the current price, normally a bar open."""
        if self.pending_order is None:
            return False

        order = self.pending_order
        self.pending_order = None

        first_fill = len(self.raw_trades)
        filled = self._execute_order(order)
        for trade in self.raw_trades[first_fill:]:
            trade["submittedTime"] = _time_to_unix(order.submitted_time)
            if order.signal_bar_start is not None:
                trade["signalBarStart"] = _time_to_unix(order.signal_bar_start)
        return filled

    def _execute_order(self, order):
        if order.side == "close":
            if not self.position:
                self._reject_order(order, "no open position")
                return False
            return self._close_position_now()
        if order.side == "resize":
            return self._resize_position_now(order)

        target_side = "long" if order.side == "buy" else "short"
        if self.position and self.position.side == target_side:
            self._reject_order(order, f"already {target_side}")
            return False

        if self.position:
            self._close_position_now()
        return self._open_position(target_side, order.size, order)

    def _open_position(self, side, size, order):
        if self.current_price is None:
            raise RuntimeError("Cannot fill an order without a market price.")

        if side == "long":
            execution_price = self.current_price * (1 + self.slippage)
            trade_type = "buy"
        else:
            execution_price = self.current_price * (1 - self.slippage)
            trade_type = "sell"

        if size is None:
            if self.entry_equity_fraction is None:
                size = 1.0
            elif self.cash <= 0 or self.entry_equity_fraction > self.leverage:
                self._reject_order(order, "insufficient equity for requested exposure")
                return False
            else:
                fraction = self.entry_equity_fraction
                # Reserve the entry fee before allocating the target notional.
                size = self.cash / (1 / fraction + self.commission) / execution_price
                if not math.isfinite(size) or not math.isfinite(size * execution_price):
                    self._reject_order(order, "requested exposure exceeds numeric range")
                    return False
                # Round down only when the floating-point result exceeds available cash.
                while (size * execution_price / self.leverage
                       + size * execution_price * self.commission > self.cash):
                    size = math.nextafter(size, 0.0)
                if size <= 0:
                    self._reject_order(order, "requested exposure is below numeric range")
                    return False
        notional = size * execution_price
        margin_required = notional / self.leverage
        entry_fee = notional * self.commission
        if margin_required + entry_fee > self.cash:
            self._reject_order(order, "insufficient cash for margin and entry commission")
            return False

        self.peak_entry_leverage = max(self.peak_entry_leverage, notional / self.cash)
        self.cash -= entry_fee
        position = Position(
            id=f"pos-{self.pos_counter}",
            side=side,
            size=size,
            entry_price=execution_price,
            entry_time=self.current_time,
            margin_required=margin_required,
            entry_fee=entry_fee,
        )
        self.pos_counter += 1
        self.position = position
        trade_id = self._log_trade(
            trade_type,
            execution_price,
            size,
            -entry_fee,
            size,
            execution_price,
            fee=entry_fee,
        )
        position.trades.append(trade_id)
        return True

    def _resize_position_now(self, order):
        position = self.position
        if not position:
            self._reject_order(order, "no open position")
            return False
        if self.current_price is None:
            raise RuntimeError("Cannot fill an order without a market price.")
        change = order.size - position.size
        if change == 0:
            return True
        long = position.side == "long"
        if change > 0:
            price = self.current_price * (1 + self.slippage if long else 1 - self.slippage)
            fee = change * price * self.commission
            margin = change * price / self.leverage
            equity = self.current_balance
            if position.margin_required + margin + fee > equity:
                self._reject_order(order, "insufficient cash for margin and entry commission")
                return False
            self.peak_entry_leverage = max(self.peak_entry_leverage, order.size * price / equity)
            position.entry_price = (position.entry_price * position.size + price * change) / order.size
            position.margin_required += margin
            position.entry_fee += fee
            self.cash -= fee
            realized = -fee
        else:
            quantity = -change
            price = self.current_price * (1 - self.slippage if long else 1 + self.slippage)
            gross = (price - position.entry_price) * quantity * (1 if long else -1)
            fee = quantity * price * self.commission
            position.margin_required *= order.size / position.size
            position.realized_gross += gross
            position.exit_fees += fee
            self.cash += gross - fee
            realized = gross - fee
        position.size = order.size
        position.resizes += 1
        bought = (change > 0) == long
        position.trades.append(self._log_trade("buy" if bought else "sell", price, abs(change), realized,
                                               position.size, position.entry_price, fee=fee))
        return True

    def _close_position_now(self):
        if not self.position:
            return False
        if self.current_price is None:
            raise RuntimeError("Cannot close a position without a market price.")

        position = self.position
        if position.side == "long":
            exit_price = self.current_price * (1 - self.slippage)
            gross_pnl = (exit_price - position.entry_price) * position.size
            trade_type = "sell"
        else:
            exit_price = self.current_price * (1 + self.slippage)
            gross_pnl = (position.entry_price - exit_price) * position.size
            trade_type = "buy"

        exit_fee = exit_price * position.size * self.commission
        exit_trade_pnl = gross_pnl - exit_fee
        # Partial reductions already moved their share into cash; the record covers the whole position.
        gross_pnl += position.realized_gross
        exit_fee += position.exit_fees
        net_pnl = gross_pnl - position.entry_fee - exit_fee - position.funding_paid
        self.cash += exit_trade_pnl

        trade_id = self._log_trade(
            trade_type,
            exit_price,
            position.size,
            exit_trade_pnl,
            0,
            None,
            fee=exit_fee,
        )
        position.trades.append(trade_id)

        finished_position = {
            "id": position.id,
            "type": position.side,
            "entryPrice": position.entry_price,
            "exitPrice": exit_price,
            "quantity": position.size,
            "grossPnl": gross_pnl,
            "entryFee": position.entry_fee,
            "exitFee": exit_fee,
            "fundingPaid": position.funding_paid,
            "pnl": net_pnl,
            "openTime": _time_to_unix(position.entry_time),
            "closeTime": self._get_unix_time(),
            "trades": position.trades,
            "balance_after": self.cash,
        }
        if position.resizes:
            finished_position["resizes"] = position.resizes
        self.trade_history.append(finished_position)
        self.position = None
        return True

    def check_maintenance(self):
        """Liquidate at an observed open or close, including adverse gaps."""
        if self.position is None or self.maintenance_margin_rate is None:
            return False
        maintenance = self.position.size * self.current_price * self.maintenance_margin_rate
        if self.current_balance > maintenance:
            return False
        if self.pending_order is not None:
            self._reject_order(self.pending_order, "cancelled by maintenance liquidation")
            self.pending_order = None
        self._close_position_now()
        self.trade_history[-1]["exitReason"] = "maintenance"
        self.liquidations += 1
        return True

    def close_position_at_market(self):
        """Immediately close at the current mark; used for end-of-run liquidation."""
        return self._close_position_now()

    def cancel_pending_order(self):
        """Cancel an unfillable order, for example after the final candle."""
        if self.pending_order is None:
            return None
        order = self.pending_order
        self.pending_order = None
        self._reject_order(order, "no next candle available for execution")
        return order

    def has_open_position(self):
        return self.position is not None

    def has_pending_order(self):
        return self.pending_order is not None

    @property
    def current_balance(self):
        """Return marked-to-market account equity, net of estimated exit fees."""
        if not self.position:
            return self.cash
        if self.current_price is None:
            raise RuntimeError("Cannot value an open position without a market price.")

        if self.position.side == "long":
            exit_price = self.current_price * (1 - self.slippage)
            gross_pnl = (exit_price - self.position.entry_price) * self.position.size
        else:
            exit_price = self.current_price * (1 + self.slippage)
            gross_pnl = (self.position.entry_price - exit_price) * self.position.size

        exit_fee = exit_price * self.position.size * self.commission
        return self.cash + gross_pnl - exit_fee
