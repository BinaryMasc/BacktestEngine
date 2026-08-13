import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engine.core import Engine


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class EngineAndCliTests(unittest.TestCase):
    def test_close_signal_fills_at_the_next_open_and_exports_result(self):
        data = """timestamp,open,high,low,close,volume
2025-01-01T00:00:00Z,100,106,99,105,100
2025-01-01T00:01:00Z,110,116,109,115,100
2025-01-01T00:02:00Z,120,126,119,125,100
"""
        strategy = """from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.calls = 0

    def update(self, current_candle):
        self.calls += 1
        if self.calls == 1:
            self.broker.buy(size=1)
        elif self.calls == 2:
            self.broker.close_position()
"""
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            data_path = directory_path / "candles.csv"
            strategy_path = directory_path / "strategy.py"
            output_path = directory_path / "result.json"
            data_path.write_text(data, encoding="utf-8")
            strategy_path.write_text(strategy, encoding="utf-8")

            engine = Engine(
                data_path=data_path,
                timeframe=None,
                strategy_path=strategy_path,
                config={"initial_balance": 1000, "output_file": output_path},
            )
            report = engine.run()
            result = json.loads(output_path.read_text(encoding="utf-8"))

        position = result["trade"]["finishedPositions"][0]
        self.assertEqual(position["entryPrice"], 110.0)
        self.assertEqual(position["exitPrice"], 120.0)
        self.assertEqual(report["total_trades"], 1)
        self.assertEqual(result["schemaVersion"], 1)
        self.assertEqual(len(result["backtest"]["equityCurve"]), 3)

    def test_cli_returns_nonzero_on_failure(self):
        command = [
            sys.executable,
            "main.py",
            "--data",
            "/tmp/backtest-engine-missing.csv",
            "--strategy",
            "scripts/test_strategy.py",
        ]
        result = subprocess.run(command, cwd=PROJECT_ROOT, capture_output=True, text=True, check=False)

        self.assertEqual(result.returncode, 1)
        self.assertIn("Error during backtest", result.stderr)

    def test_generator_creates_its_output_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(PROJECT_ROOT / "generate_test_data.py")],
                cwd=directory,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((Path(directory) / "dat/test_data.csv").is_file())
