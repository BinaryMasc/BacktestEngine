# Backtest Engine

A small, deterministic Python CLI for checking trading-strategy ideas against historical OHLCV candles. It is designed for scripts and LLM-generated strategies, while keeping the simulation rules explicit and testable.

The engine is reliable for the bar-based model described below. It is **not** an exchange simulator or investment advice.

## What it does

- Loads validated chronological OHLCV CSV data and optionally resamples it.
- Runs one custom Python `Strategy` against each completed candle.
- Queues strategy orders at candle close and fills them at the **next candle's open**.
- Simulates one net long or short position with configurable commission and slippage.
- Reports net P&L, win rate, rejected orders, and maximum drawdown from marked-to-market equity.
- Exports a versioned JSON result containing the report, equity curve, fills, positions, and rejected orders.

## Quick start

Python 3.10 or newer is required.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .

backtest-engine \
  --data examples/sample_ohlcv_m1.csv \
  --strategy scripts/test_strategy.py \
  --timeframe M1 \
  --output results/sample_result.json
```

The example signals a long after the second candle and a close after the fifth; those orders fill at the following candle opens. If you do not install the console command, replace `backtest-engine` with `python main.py`.

To create a separate local fixture, run `python generate_test_data.py`; it creates `dat/test_data.csv`.

## CSV contract

The CSV must contain one of `timestamp`, `date`, `time`, or `datetime`, plus these required numeric columns:

```text
timestamp,open,high,low,close
```

`volume` is optional and defaults to zero. Data is converted to UTC and must have strictly increasing, unique timestamps. OHLC values must be finite and positive, with `low <= open/close <= high`.

Timestamps represent the **start** of each source candle. For example, a row timestamped `00:05` is the candle that opens at `00:05`. A strategy receives that completed candle after its close; an order submitted from it fills at the next row's open.

### Timeframes

`--timeframe` is optional. Without it, the supplied candles are used as-is. Named options are `M1`, `M5`, `M15`, `M30`, `H1`, `H4`, and `D1`; fixed pandas offsets such as `15min` and `1h` also work.

The target must be a whole multiple of the source interval. Incomplete resampled bars are dropped rather than used as if they were complete.

## Configuration

`config.json` is used by default. Pass `--config path/to/config.json` to use another file.

```json
{
  "initial_balance": 100000.0,
  "leverage": 500.0,
  "slippage": 0.0001,
  "commission": 0.0002
}
```

- `initial_balance`: starting account equity; must be greater than zero.
- `leverage`: used for the entry affordability check: `notional / leverage + entry_fee <= cash`.
- `slippage`: decimal adverse price adjustment per fill. `0.0001` is 1 basis point (0.01%).
- `commission`: decimal fee charged on each fill. `0.0002` is 2 basis points (0.02%).

All rates must be between `0` (inclusive) and `1` (exclusive). The account supports one net position, so leverage is deliberately a simple affordability model; it does not model exchange-specific maintenance margin, liquidation, funding, borrowing, or bankruptcy rules.

## Strategy contract

The strategy path must be a Python module exposing a `Strategy` class. It receives the broker in its constructor and implements `update(current_candle)`. Inheriting `BaseStrategy` is recommended but not required.

```python
from strategies.base import BaseStrategy


class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.candle_count = 0

    def update(self, current_candle):
        self.candle_count += 1

        if self.candle_count == 2:
            self.broker.buy(size=1.0)
        elif self.candle_count == 5:
            self.broker.close_position()
```

`current_candle` is a pandas `Series` containing `open`, `high`, `low`, `close`, and `volume`; its name is the timestamp.

### Broker API

- `buy(size)`: queue a long entry for the next candle open. If currently short, it closes the short and opens the requested long at that open.
- `sell(size)`: queue a short entry for the next candle open. If currently long, it closes the long and opens the requested short at that open.
- `close_position()`: queue a close for the next candle open.
- `has_open_position()`: whether a position is currently open.
- `has_pending_order()`: whether an order is waiting for the next candle.
- `current_balance`: marked-to-market account equity, including unrealized P&L and estimated exit fees. It is not cash alone.

Only one pending order is allowed. A final-candle signal is rejected because no subsequent candle open exists. Any already-open position is automatically closed at the final candle close so the final report is realized. `size` is quantity in the instrument's base units (for example, BTC for a BTC/USDT series).

## Result JSON

`--output` writes a native, versioned Backtest Engine result. Parent directories are created automatically.

```text
schemaVersion
backtest.report
backtest.equityCurve       # UTC Unix seconds and marked-to-market equity
trade.tradeHistory         # individual entry and exit fills
trade.finishedPositions    # net P&L includes entry and exit fees
trade.rejectedOrders
```

This schema is intentionally documented as the engine's own format. It is not advertised as compatible with another tool unless an importer test is added for that tool's pinned schema version.

## Simulation assumptions and limits

- This is a bar-based market-order simulator. It does not model intrabar order priority, limit/stop orders, partial fills, spreads, or market impact.
- Slippage is a fixed adverse percentage. Commission is charged on both entry and exit.
- Drawdown is calculated from candle-close marked-to-market equity. It cannot show a path inside an OHLC candle; use finer-grained data when that matters.
- Multi-asset portfolios, maintenance margin, liquidation, funding, and exchange-specific rules are outside this project's intentionally small scope.

For strategy viability, use data and costs representative of the venue, test out-of-sample periods, and treat results as a research signal rather than a guarantee.

## Testing

```bash
python -m unittest discover -v
```

The regression suite covers next-open execution, fee-inclusive trade P&L, marked-to-market drawdown, CSV validation and resampling, JSON output, CLI failures, and fixture generation.

## Safety for agent-generated strategies

Strategy modules are executed as normal Python code in the current process. Run only trusted strategies. If an LLM or another user generates code you have not reviewed, execute the engine in an isolated environment with no credentials or sensitive files.
