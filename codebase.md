# Backtest Engine Codebase

`README.md` is the user-facing contract. This note is a compact map of the implementation.

```text
engine/
  data_loader.py  validated UTC OHLCV loading and conservative resampling
  broker.py       one-position, next-open order simulation and trade ledger
  reporter.py     report, equity curve, and JSON export
  core.py         event loop and dynamic strategy loading
strategies/base.py  optional base class for Strategy modules
scripts/test_strategy.py  runnable example strategy
examples/            committed small CSV for the README quick start
tests/               standard-library regression suite
main.py              CLI entry point
```

## Event order

For each source or resampled candle, the engine:

1. Marks the broker to the candle open and fills any order queued by the prior candle.
2. Marks the broker to the candle close.
3. Calls `Strategy.update(candle)`, which may queue one order for the next open.
4. Records marked-to-market equity at the close.

The engine cancels an order queued on the final candle, because there is no next open. It then liquidates an existing position at that final close so reports contain realized final equity.

## Design boundaries

The broker intentionally supports a single net position and market orders only. It validates positive finite prices, quantities, balances, and leverage; slippage and commission are non-negative decimal rates. Position P&L is net of both entry and exit fees.

The current leverage rule is an entry affordability check, not a venue-specific margin simulator. Maintenance margin, liquidation, funding, multi-asset portfolios, and intrabar execution are outside scope and are described in the README.

## Development

```bash
python -m pip install -e .
python -m unittest discover -v
```

Keep changes small and add a regression test whenever a simulation rule changes. The test suite is deliberately based on `unittest`, so no development-only test dependency is required.
