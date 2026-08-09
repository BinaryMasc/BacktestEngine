"""Backtest event loop."""

import importlib.util
import os
import sys

from engine.broker import Broker
from engine.data_loader import DataLoader
from engine.reporter import Reporter


class Engine:
    def __init__(self, data_path, timeframe, strategy_path, config=None):
        config = config or {}
        initial_balance = config.get("initial_balance", 10000.0)
        leverage = config.get("leverage", 1.0)
        slippage = config.get("slippage", 0.0)
        commission = config.get("commission", 0.0)

        self.data_loader = DataLoader(data_path, timeframe)
        self.broker = Broker(
            initial_balance=initial_balance,
            leverage=leverage,
            slippage=slippage,
            commission=commission,
        )
        self.reporter = Reporter(self.broker, self.broker.initial_balance)
        self.strategy_path = strategy_path
        self.output_file = config.get("output_file")
        self.strategy = self._load_strategy()

    def _load_strategy(self):
        print(f"Loading strategy from {self.strategy_path}...")
        if not os.path.isfile(self.strategy_path):
            raise FileNotFoundError(f"Strategy file not found: {self.strategy_path}")

        module_name = f"backtest_strategy_{abs(hash(os.path.abspath(self.strategy_path)))}"
        spec = importlib.util.spec_from_file_location(module_name, self.strategy_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not load strategy module: {self.strategy_path}")

        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        if not hasattr(module, "Strategy"):
            raise AttributeError("The strategy script must define a class named 'Strategy'.")

        strategy = module.Strategy(self.broker)
        if not callable(getattr(strategy, "update", None)):
            raise TypeError("Strategy must implement update(current_candle).")
        return strategy

    def run(self):
        """Run a close-signal/next-open-fill backtest and return its report."""
        print("Starting backtest...")
        last_candle = None

        for candle in self.data_loader.get_iterator():
            candle_time = candle.name

            # Orders submitted after the previous candle close fill at this
            # candle's open. The strategy cannot observe this candle before
            # that fill occurs.
            self.broker.update_price(candle["open"], candle_time)
            self.broker.execute_pending_order()

            # Strategies receive a completed candle and may queue an order for
            # the next candle. The close price remains available for valuation.
            self.broker.update_price(candle["close"], candle_time)
            self.strategy.update(candle)
            self.reporter.record_equity(candle_time)
            last_candle = candle

        if last_candle is None:
            raise ValueError("Backtest requires at least one candle.")

        # A final-candle signal has no future open at which to fill, so it is
        # cancelled. Existing exposure is liquidated at the final close so the
        # report always contains a realized final balance.
        self.broker.cancel_pending_order()
        if self.broker.has_open_position():
            self.broker.update_price(last_candle["close"], last_candle.name)
            self.broker.close_position_at_market()
            self.reporter.record_equity(last_candle.name)

        report = self.reporter.generate_report()
        print("Backtest finished.")
        self.reporter.print_report(report)
        if self.output_file:
            self.reporter.export_json(self.output_file)
        return report
