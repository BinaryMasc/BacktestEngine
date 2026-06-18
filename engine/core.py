import importlib.util
import os
import sys

from engine.data_loader import DataLoader
from engine.broker import Broker
from engine.reporter import Reporter

class Engine:
    def __init__(self, data_path, timeframe, strategy_path, config=None):
        if config is None:
            config = {}
        initial_balance = config.get("initial_balance", 10000.0)
        leverage = config.get("leverage", 1.0)
        slippage = config.get("slippage", 0.0)
        commission = config.get("commission", 0.0)
        
        self.data_loader = DataLoader(data_path, timeframe)
        self.broker = Broker(initial_balance=initial_balance, leverage=leverage, slippage=slippage, commission=commission)
        self.reporter = Reporter(self.broker, initial_balance)
        self.strategy_path = strategy_path
        self.output_file = config.get("output_file", None)
        self.strategy = self._load_strategy()

    def _load_strategy(self):
        print(f"Loading strategy from {self.strategy_path}...")
        if not os.path.exists(self.strategy_path):
            raise FileNotFoundError(f"Strategy file not found: {self.strategy_path}")

        module_name = "custom_strategy"
        spec = importlib.util.spec_from_file_location(module_name, self.strategy_path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)

        if not hasattr(module, 'Strategy'):
            raise AttributeError("The strategy script must define a class named 'Strategy'.")

        return module.Strategy(self.broker)

    def run(self):
        print("Starting backtest...")
        data_iterator = self.data_loader.get_iterator()
        
        for candle in data_iterator:
            # We assume the decision logic evaluates at the close of the candle.
            # Thus, execution of logic happens and fills occur at that candle's close 
            # (or next open if we implement slippage/delay).
            # For simplicity, current price is the close price.
            current_time = candle.name
            current_price = candle['close']
            
            self.broker.update_price(current_price, current_time)
            
            # Pass the candle to the strategy
            self.strategy.update(candle)
            
        # Close any open position at the end of the backtest
        if self.broker.has_open_position():
            self.broker.close_position()

        print("Backtest finished.")
        self.reporter.print_report()
        
        if self.output_file:
            self.reporter.export_json(self.output_file)
