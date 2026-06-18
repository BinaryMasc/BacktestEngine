# Backtest Engine Codebase

This document provides a high-level overview of the Backtest Engine architecture and its core modules.

## Overview
The Backtest Engine is a CLI-based tool designed in Python. It parses historical CSV market data, simulates broker orders dynamically, and calculates performance KPIs. It is designed to be highly modular, allowing agents and users to inject custom strategy scripts.

## Directory Structure
```text
BacktestEngine/
│
├── engine/                 # Core engine components
│   ├── data_loader.py      # Parses CSV and resamples timeframes
│   ├── broker.py           # Simulates trades, balances, and positions
│   ├── reporter.py         # Generates backtest KPI reports
│   └── core.py             # Main event loop linking data, broker, and strategy
│
├── strategies/             # Strategy templates and interfaces
│   └── base.py             # Contains BaseStrategy for scripts to inherit from
│
├── scripts/                # Custom strategy scripts
│   └── test_strategy.py    # Example strategy
│
├── dat/                    # Market data storage
│   └── test_data.csv       # Example data generated for tests
│
├── main.py                 # CLI Entry point
├── config.json             # Engine configuration (balance, leverage)
├── generate_test_data.py   # Utility script to generate a dummy dataset
└── requirements.txt        # Python dependencies (pandas)
```

---

## Core Components

### `engine/data_loader.py`
The `DataLoader` class uses `pandas` to read the CSV and guarantees that `open`, `high`, `low`, `close`, and `volume` columns exist. If the user passes a `--timeframe` argument (e.g., `M5`), it leverages pandas resampling functionality to group smaller timeframe candles (e.g., 1-minute data) into the requested target timeframe.
It provides a `.get_iterator()` method which yields the data row by row.

### `engine/broker.py`
The `Broker` class simulates the account logic.
- **State**: Tracks `initial_balance`, current `cash`, active `Position`, and `leverage`.
- **Methods**: Exposes `buy()`, `sell()`, and `close_position()` commands.
- **Execution**: Evaluates the required margin (`cost / leverage`) against the available balance based on the current price. When a position is closed, it records the entry/exit prices, timestamps, and the PnL into its `trade_history`.

### `engine/reporter.py`
The `Reporter` class digests the `trade_history` from the `Broker`.
- Calculates total trades, winning/losing trades, win rate (%), total return (%), and maximum drawdown (%).
- It provides a `print_report()` function to format and display these statistics in the terminal.
- It provides an `export_json(filepath)` function to export the complete sequence of raw trades and finished positions into a session JSON structure compatible with external analysis tools (like OpenBackTest).

### `engine/core.py`
The `Engine` class binds all the moving parts. 
- It initializes the `DataLoader`, `Broker`, and `Reporter`.
- It uses Python's `importlib.util` to dynamically load the strategy script specified by the user's `--strategy` flag.
- **The Event Loop**: It iterates through the dataset tick-by-tick (or candle-by-candle), calling the strategy's `.update()` method and keeping the broker updated with the latest price.

---

## Strategy Integration

### `strategies/base.py`
Provides the `BaseStrategy` class that takes a `broker` instance. Custom scripts inherit from this base class and must implement the `update(self, current_candle)` method. 

### `main.py`
The CLI tool uses `argparse`. It takes arguments:
- `--data`: (Required) Path to the CSV.
- `--timeframe`: (Optional) Desired resampling timeframe.
- `--strategy`: (Required) Path to the custom Python strategy.
- `--config`: (Optional) Path to JSON config file. Defaults to `config.json`.
- `-o, --output`: (Optional) Export results to the specified JSON file.

It loads the configuration file to extract `initial_balance` and `leverage`, overrides `output_file` if the `-o` argument is provided, and wraps the execution in a try-catch block for clean error logging.
