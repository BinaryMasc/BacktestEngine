# Using Backtest Engine

Run commands from the repository root. Use Python 3.10 or newer. On a fresh checkout, create a virtual environment with `python -m venv .venv` and install the project with `.venv/bin/python -m pip install -e .`.

## Run a backtest

Start with the bundled candles and example strategy to verify the installation.

```bash
.venv/bin/python main.py \
  --data examples/sample_ohlcv_m1.csv \
  --strategy scripts/test_strategy.py \
  --timeframe M1 \
  --config config.json \
  --output results/agent-smoke.json
```

For a research run, substitute the data and strategy paths and choose a distinct output filename. The CSV needs ordered, unique bar-start timestamps and numeric `open`, `high`, `low`, and `close` columns. Volume is optional. Omit `--timeframe` to keep the input bars, or use a whole multiple of their interval to resample. See the [README](README.md) for timestamp units, session calendars, sizing, and fees.

## Write a script

Include a comment header at the top of every script you create or modify. Identify the author, briefly state the hypothesis the script is based on, and record the script version. Place the header after the shebang if there is one.

```python
# author: <author name>
# hypothesis: <hypothesis the script is based on>
# version: <script version>
```

## Write a strategy

- Use `scripts/test_strategy.py` as the minimal example. Export a class named `Strategy` that accepts a broker and implements `update(current_candle)`.
- Compute signals from completed candles. `current_candle.name` is the UTC bar start and `broker.current_time` is the decision time at the close.
- Queue entries with `broker.buy(size=...)` or `broker.sell(size=...)` and exits with `broker.close_position()`. The engine fills at the next bar's open and supports one net position and one pending order. Change the size of an open position with `broker.resize_position(size)`, which trades only the difference. Explicit sizes are in base units.
- Keep every version and variant of a strategy in one script. Define each version as a named class in that file, for example a base class plus subclasses that change parameters, and point the module-level `Strategy` export at the current candidate. Do not create separate wrapper scripts per version. When an evaluator or test needs another version, select its class by name from the same file.
- Keep local experiments under `strategies/tests/`. Git ignores these files. Keep regression tests in `tests/` and give shared examples or evaluators a version-controlled strategy.

## Check the result

Read `backtest.report` for net return, closed trades, close-to-close drawdown, and rejection count. Inspect `trade.rejectedOrders` for missed entries and `trade.tradeHistory` for fill times, quantities, and fees. The last open position is closed at the final bar's close.

When comparing strategies, record the data period, timeframe, position sizing, commission, and slippage. Costs are decimal rates per fill. Use `backtest.metadata` to identify the inputs and effective settings. Identify which dates were used for tuning and which were reserved for evaluation.

Run `.venv/bin/python -m unittest discover -v` after changes to engine or strategy behavior. The suite includes a small synthetic pullback test and a historical fill check that runs when the original BTC dataset is available locally.
