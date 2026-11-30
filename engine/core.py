"""Backtest event loop."""

import hashlib
import importlib.util
import os
from pathlib import Path
import sys

from engine.broker import Broker
from engine.data_loader import DataLoader, file_digest
from engine.reporter import Reporter


BROKER_OPTIONS = (
    "initial_balance", "leverage", "slippage", "commission",
    "entry_equity_fraction", "maintenance_margin_rate",
)


class Engine:
    def __init__(self, data_path, timeframe, strategy_path, config=None):
        config = config or {}
        self.broker_options = {key: config[key] for key in BROKER_OPTIONS if key in config}
        self.data_loader = DataLoader(
            data_path, timeframe, source_timeframe=config.get("source_timeframe"),
            session_calendar=config.get("session_calendar"), timestamp_unit=config.get("timestamp_unit"),
        )
        self.strategy_path = strategy_path
        self.output_file = config.get("output_file")
        self._started = False
        self._reset_run()

    def _reset_run(self):
        self.broker = Broker(**self.broker_options)
        self.reporter = Reporter(self.broker, self.broker.initial_balance)
        self.strategy, source_hash = self._load_strategy()
        loader = self.data_loader
        entry_path = Path(self.strategy_path).resolve()
        base_files = set()
        for cls in type(self.strategy).__mro__:
            filename = getattr(sys.modules.get(cls.__module__), "__file__", None)
            if filename and Path(filename).is_file():
                base_files.add(Path(filename).resolve())
        base_files.discard(entry_path)
        self.reporter.metadata = {
            "strategy": str(self.strategy_path),
            "strategySources": {str(entry_path): source_hash},
            "baseFilesOnDisk": {str(path): file_digest(path) for path in sorted(base_files)},
            "data": str(loader.data_path), "dataSha256": loader.data_digest,
            "timeframe": loader.timeframe, "sourceInterval": str(loader.source_interval),
            "timestampUnit": loader.timestamp_unit,
            "calendarSha256": loader.calendar_digest,
            "config": {name: getattr(self.broker, name) for name in BROKER_OPTIONS},
        }

    def _load_strategy(self):
        print(f"Loading strategy from {self.strategy_path}...")
        if not os.path.isfile(self.strategy_path):
            raise FileNotFoundError(f"Strategy file not found: {self.strategy_path}")

        module_name = f"backtest_strategy_{abs(hash(os.path.abspath(self.strategy_path)))}"
        spec = importlib.util.spec_from_file_location(module_name, self.strategy_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not load strategy module: {self.strategy_path}")

        source = Path(self.strategy_path).read_bytes()
        code = compile(source, spec.origin, "exec", dont_inherit=True)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        exec(code, module.__dict__)
        if not hasattr(module, "Strategy"):
            raise AttributeError("The strategy script must define a class named 'Strategy'.")

        strategy = module.Strategy(self.broker)
        if not callable(getattr(strategy, "update", None)):
            raise TypeError("Strategy must implement update(current_candle).")
        return strategy, hashlib.sha256(source).hexdigest()

    def run(self):
        """Run a close-signal/next-open-fill backtest and return its report."""
        if self._started:
            self._reset_run()
        self._started = True
        print("Starting backtest...")
        last_candle = None

        for candle in self.data_loader.get_iterator():
            candle_time = candle.name

            # Orders submitted after the previous candle close fill at this
            # candle's open. The strategy cannot observe this candle before
            # that fill occurs.
            self.broker.update_price(candle["open"], candle_time)
            self.broker.check_maintenance()
            if self.broker.execute_pending_order():
                self.broker.check_maintenance()

            # Strategies receive a completed candle and may queue an order for
            # the next candle. The close price remains available for valuation.
            close_time = self.data_loader.close_time(candle_time)
            self.broker.update_price(candle["close"], close_time)
            self.broker.check_maintenance()
            self.broker.signal_bar_start = candle_time
            self.strategy.update(candle)
            self.reporter.record_equity(close_time)
            last_candle = candle

        if last_candle is None:
            raise ValueError("Backtest requires at least one candle.")

        # A final-candle signal has no future open at which to fill, so it is
        # cancelled. Existing exposure is liquidated at the final close so the
        # report always contains a realized final balance.
        self.broker.cancel_pending_order()
        if self.broker.has_open_position():
            self.broker.close_position_at_market()
            self.broker.trade_history[-1]["exitReason"] = "end_of_data"
            self.reporter.record_equity(close_time)

        report = self.reporter.generate_report()
        print("Backtest finished.")
        self.reporter.print_report(report)
        if self.output_file:
            self.reporter.export_json(self.output_file)
        return report
