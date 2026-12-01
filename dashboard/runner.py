# author: Claude Opus 5.5
# hypothesis: n/a (tooling) - run any named strategy class from one script so versions stay in a single file
# version: 1.0.0

"""Run one backtest with an explicitly selected strategy class.

The engine itself always instantiates the module-level ``Strategy`` export.
AGENTS.md keeps every version of a strategy as a named class in one file, so
this runner loads the same file the same way and instantiates the requested
class instead. The selected class and symbol are added to the result metadata.

    .venv/bin/python -m dashboard.runner --data data/x.csv \
        --strategy strategies/range_fade.py --class-name TwoDayRangeFade \
        --timeframe H1 --config config.json --output results/dashboard/x.json
"""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from engine.core import Engine  # noqa: E402


class SelectedClassEngine(Engine):
    """Engine that instantiates ``class_name`` instead of ``Strategy``."""

    def __init__(self, data_path, timeframe, strategy_path, config=None, *, class_name=None,
                 symbol=None):
        self.class_name = class_name or "Strategy"
        self.symbol = symbol
        super().__init__(data_path, timeframe, strategy_path, config)

    def _reset_run(self):
        super()._reset_run()
        self.reporter.metadata["strategyClass"] = self.resolved_class_name
        if self.symbol:
            self.reporter.metadata["symbol"] = self.symbol

    def _load_strategy(self):
        print(f"Loading strategy {self.class_name} from {self.strategy_path}...")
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
        cls = getattr(module, self.class_name, None)
        if not isinstance(cls, type):
            raise AttributeError(f"The strategy script does not define a class named '{self.class_name}'.")
        self.resolved_class_name = cls.__name__ if self.class_name != "Strategy" else (
            f"Strategy ({cls.__name__})" if cls.__name__ != "Strategy" else "Strategy")
        strategy = cls(self.broker)
        if not callable(getattr(strategy, "update", None)):
            raise TypeError("Strategy must implement update(current_candle).")
        return strategy, hashlib.sha256(source).hexdigest()


def build_parser():
    parser = argparse.ArgumentParser(description="Run a named strategy class.")
    parser.add_argument("--data", required=True)
    parser.add_argument("--strategy", required=True)
    parser.add_argument("--class-name", default="Strategy")
    parser.add_argument("--timeframe", default=None)
    parser.add_argument("--config", default=str(PROJECT_ROOT / "config.json"))
    parser.add_argument("--config-overrides", default="{}", help="JSON object merged over --config.")
    parser.add_argument("--symbol", default=None)
    parser.add_argument("--output", required=True)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        with open(args.config, encoding="utf-8") as file:
            config = json.load(file)
        overrides = json.loads(args.config_overrides)
        if not isinstance(config, dict) or not isinstance(overrides, dict):
            raise ValueError("Configuration must be a JSON object.")
        config.update(overrides)
        config["output_file"] = args.output
        engine = SelectedClassEngine(args.data, args.timeframe or None, args.strategy, config,
                                     class_name=args.class_name, symbol=args.symbol)
        engine.run()
    except Exception as error:
        print(f"Error during backtest: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
