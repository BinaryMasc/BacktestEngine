# Backtest Engine

A lightweight, agent-friendly Python CLI tool for backtesting trading strategies against historical CSV data.

## Features
- Parse historical CSV market data easily.
- Timeframe resampling (e.g., test a strategy on M5 using M1 data).
- Simulates broker interactions (Buy, Sell, Close).
- Centralized reporting on strategy performance.
- Easily plug in custom scripts created by agents.
- Generate reports in JSON format compatible with OpenBackTest.
- Agents such as Hermes can iterate on a trading idea, get results and report findings.

## Installation

Install the required dependencies:
```bash
pip install -r requirements.txt
```

## Usage

The engine is run entirely via the CLI using `main.py`.

```bash
python main.py --data dat/btc_usdt_m1_jan2025-apr2026.csv --timeframe M5 --strategy scripts/my-custom-strategy.py
```

### Arguments:
- `--data`: Path to the historical CSV file. The CSV should contain columns like `timestamp`, `open`, `high`, `low`, `close`, `volume` (or `datetime`).
- `--timeframe`: The target timeframe for the backtest (e.g., `M1`, `M5`, `H1`, `D1`). Note: This uses pandas offset aliases (e.g., `1min`, `5min`, `1h`, `1D`).
- `--strategy`: Path to your custom strategy Python file.
- `--config`: (Optional) Path to a custom JSON configuration file. Defaults to `config.json`.
- `-o, --output`: (Optional) Export backtest results as a JSON session file compatible with OpenBackTest.

---

## Configuration

You can customize engine properties via `config.json` at the root of the project. If it exists, the engine will load it automatically.

```json
{
    "initial_balance": 10000.0,
    "leverage": 500.0
}
```
- **`initial_balance`**: The starting cash balance.
- **`leverage`**: The leverage used to calculate margin requirements for trades. For example, x500 leverage means opening a $100,000 position only requires $200 in margin.

---

## How to Create a Custom Strategy

Strategies are simple Python scripts. To create one, you define a class that inherits from `BaseStrategy`. The engine will call your `update()` method on every new candle.

### Strategy Template

Create a file in the `scripts/` directory (e.g., `scripts/my_strategy.py`):

```python
from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        # Initialize any variables, indicators, or state here
        self.fast_ma = []
        self.slow_ma = []

    def update(self, current_candle):
        """
        Called on every new candle.
        
        :param current_candle: A pandas Series containing 'open', 'high', 'low', 'close', 'volume', and the timestamp as the name.
        """
        # Example: Simple moving average logic
        close_price = current_candle['close']
        
        # Make decisions and interact with the broker
        if close_price < 50000 and not self.broker.has_open_position():
            self.broker.buy(size=1.0)
            
        elif close_price > 60000 and self.broker.has_open_position():
            self.broker.close_position()
```

### Broker API
Inside your strategy, you have access to `self.broker`, which provides the following methods:
- `self.broker.buy(size=1.0)`: Opens a long position.
- `self.broker.sell(size=1.0)`: Opens a short position.
- `self.broker.close_position()`: Closes any currently open position.
- `self.broker.has_open_position()`: Returns `True` if you are currently holding a position.
- `self.broker.current_balance`: Returns the current account balance (cash).
