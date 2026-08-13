"""Command-line entry point for the backtest engine."""

import argparse
import json
from pathlib import Path
import sys

from engine.core import Engine


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"


def build_parser():
    parser = argparse.ArgumentParser(description="Run a strategy against historical OHLCV CSV data.")
    parser.add_argument("--data", required=True, help="Path to the historical CSV data file.")
    parser.add_argument("--timeframe", default=None, help="Optional target timeframe (for example M5, H1, 15min).")
    parser.add_argument("--strategy", required=True, help="Path to a Python strategy file defining Strategy.")
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG_PATH),
        help="Path to a JSON configuration file (defaults to the project config.json).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Write the structured backtest result JSON to this path.",
    )
    return parser


def load_config(path):
    config_path = Path(path)
    if not config_path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")
    try:
        with config_path.open("r", encoding="utf-8") as file:
            config = json.load(file)
    except json.JSONDecodeError as error:
        raise ValueError(f"Configuration file is not valid JSON: {config_path}") from error
    if not isinstance(config, dict):
        raise ValueError("Configuration JSON must contain an object at its root.")
    return config


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        config = load_config(args.config)
        if args.output:
            config["output_file"] = args.output

        engine = Engine(
            data_path=args.data,
            timeframe=args.timeframe,
            strategy_path=args.strategy,
            config=config,
        )
        engine.run()
    except Exception as error:
        print(f"Error during backtest: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
