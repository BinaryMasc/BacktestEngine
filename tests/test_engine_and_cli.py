import hashlib
import json
import os
import py_compile
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engine.core import Engine


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class EngineAndCliTests(unittest.TestCase):
    def test_same_size_strategy_edit_executes_the_exported_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "strategy.py"
            result = Path(directory) / "result.json"
            first = (b"from strategies.base import BaseStrategy\n"
                     b"class Strategy(BaseStrategy):\n"
                     b"    def update(self, candle): self.broker.buy(1)\n")
            path.write_bytes(first)
            timestamp = path.stat().st_mtime_ns
            py_compile.compile(str(path), doraise=True,
                               invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
            engine = Engine(PROJECT_ROOT / "examples/sample_ohlcv_m1.csv", "M1", path,
                            {"output_file": result})
            for quantity, source in [(1, first), (2, first.replace(b"buy(1)", b"buy(2)"))]:
                path.write_bytes(source)
                os.utime(path, ns=(timestamp, timestamp))
                engine.run()
                exported = json.loads(result.read_text())
                hashes = exported["backtest"]["metadata"]["strategySources"]
                self.assertEqual(hashes[str(path.resolve())], hashlib.sha256(source).hexdigest())
                self.assertEqual(exported["trade"]["tradeHistory"][0]["quantity"], quantity)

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
            self.assertEqual(report, engine.run())
            self.assertEqual(result, json.loads(output_path.read_text(encoding="utf-8")))
            self.assertEqual(result["backtest"]["equityCurve"][-1]["time"], 1735689780)
            self.assertEqual(len(result["backtest"]["metadata"]["dataSha256"]), 64)

        position = result["trade"]["finishedPositions"][0]
        entry = result["trade"]["tradeHistory"][0]
        self.assertEqual(entry["signalBarStart"], 1735689600)
        self.assertEqual(entry["submittedTime"], 1735689660)
        self.assertEqual(entry["time"], 1735689660)
        self.assertEqual(position["entryPrice"], 110.0)
        self.assertEqual(position["exitPrice"], 120.0)
        self.assertEqual(report["total_trades"], 1)
        self.assertEqual(result["schemaVersion"], 1)
        self.assertEqual(len(result["backtest"]["equityCurve"]), 3)

    def test_funding_is_charged_to_the_position_held_into_each_settlement(self):
        data = """timestamp,open,high,low,close,volume
2025-01-01T00:00:00Z,100,106,99,105,100
2025-01-01T00:01:00Z,110,116,109,115,100
2025-01-01T00:02:00Z,120,126,119,125,100
2025-01-01T00:03:00Z,130,136,129,135,100
2025-01-01T00:04:00Z,140,146,139,145,100
"""
        # The 00:01 settlement lands on the entry fill and is not charged; 00:02 and
        # 00:03 are, at those opens. The 00:03 payment precedes the close filled there.
        funding = """timestamp,rate
2025-01-01T00:00:00Z,0.5
2025-01-01T00:01:00Z,0.5
2025-01-01T00:02:00Z,0.01
2025-01-01T00:03:00Z,-0.02
2025-01-01T00:04:00Z,0.5
"""
        strategy = """from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.calls = 0
        self.seen = []

    def update(self, current_candle):
        self.calls += 1
        self.seen.append(self.broker.last_funding_rate)
        if self.calls == 1:
            self.broker.buy(size=2)
        elif self.calls == 3:
            self.broker.close_position()
"""
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            (directory_path / "candles.csv").write_text(data, encoding="utf-8")
            (directory_path / "funding.csv").write_text(funding, encoding="utf-8")
            (directory_path / "strategy.py").write_text(strategy, encoding="utf-8")
            engine = Engine(directory_path / "candles.csv", None, directory_path / "strategy.py",
                            {"initial_balance": 1000, "funding_rates": str(directory_path / "funding.csv")})
            report = engine.run()

        position = engine.broker.trade_history[0]
        paid = 2 * 120 * 0.01 + 2 * 130 * -0.02
        self.assertAlmostEqual(position["fundingPaid"], paid)
        self.assertAlmostEqual(position["pnl"], 2 * (130 - 110) - paid)
        self.assertAlmostEqual(report["final_balance"], 1000 + 2 * (130 - 110) - paid, places=2)
        self.assertAlmostEqual(report["funding_paid"], paid)
        self.assertEqual(engine.strategy.seen, [None, 0.5, 0.01, -0.02, 0.5])
        self.assertEqual(len(engine.reporter.metadata["fundingRatesSha256"]), 64)

    def test_last_open_and_forced_close_have_distinct_times(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / "two-bars.csv"
            data.write_text("timestamp,open,high,low,close\n"
                            "2025-01-01T00:00Z,100,100,100,100\n"
                            "2025-01-01T00:05Z,100,102,99,101\n")
            strategy = Path(directory) / "buy.py"
            strategy.write_text("from strategies.base import BaseStrategy\n"
                                "class Strategy(BaseStrategy):\n"
                                "    def update(self, candle): self.broker.buy()\n")
            engine = Engine(data, "M5", strategy)
            engine.run()
            trade = engine.broker.trade_history[0]
            self.assertEqual(trade["exitReason"], "end_of_data")
            self.assertEqual(trade["closeTime"] - trade["openTime"], 300)
            self.assertEqual(engine.reporter.equity_curve[-1]["time"], trade["closeTime"])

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
