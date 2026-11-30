import hashlib
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import random
import tempfile
import unittest

import pandas as pd

from engine.core import Engine
from engine.data_loader import file_digest
from scripts.evaluate_pullback import STRATEGY, sample_slots


class PullbackTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.presets = {5: STRATEGY}
        for version, lookback, threshold, hold in [
            (2, 3, -0.00175, 30), (3, 24, -0.00148, 24), (4, 12, -0.00260, 18),
        ]:
            path = Path(directory.name) / f"pullback_v{version}.py"
            path.write_text(
                "from strategies.pullback import TimedPullback\n\n"
                "class Strategy(TimedPullback):\n"
                f"    LOOKBACK_BARS = {lookback}\n"
                f"    RETURN_THRESHOLD = {threshold}\n"
                f"    HOLD_BARS = {hold}\n"
            )
            self.presets[version] = path

    def test_presets_use_bar_start_window_and_distinct_thresholds(self):
        times = pd.date_range("2025-01-01 17:00", periods=72, freq="5min", tz="UTC")
        prices = [100.0 if t.hour < 19 else 99.745 for t in times]
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            path = Path(directory) / "candles.csv"
            pd.DataFrame(dict(timestamp=times, open=prices, high=prices, low=prices, close=prices)).to_csv(path, index=False)
            for version, hold in [(2, 30), (3, 24), (4, None), (5, 18)]:
                with self.subTest(version=version):
                    engine = Engine(path, "M5", self.presets[version])
                    engine.run()
                    trades = engine.broker.trade_history
                    if hold is None:
                        self.assertEqual(trades, [])
                    else:
                        self.assertEqual(len(trades), 1)
                        self.assertEqual(trades[0]["openTime"], int(times[25].timestamp()))
                        self.assertEqual(trades[0]["closeTime"] - trades[0]["openTime"], hold * 300)

    def test_original_btc_fill_ledgers(self):
        root = Path(__file__).resolve().parents[1]
        path = root / "data/btc_usdt_m1_jan2025-apr2026.csv"
        if not path.exists():
            self.skipTest("Original local BTC minute data is unavailable.")
        expected_data = "624c936907181fa8f73df6d9af296818e410d406ef27826c12c7503485c2acd1"
        self.assertEqual(file_digest(path), expected_data, "BTC regression fixture has changed")
        # Fingerprints of the saved pre-refactor fills in execution order.
        expected = {
            2: "949f3ecd35974d7b63509d81fe088f4613819cf939545b05a60a77436d2cf450",
            3: "93f252d7b65f34972800a239a4ec10e7425619deb57e47b55731499bdd7325cc",
            4: "521f9539f2207590549d56d16ce4a5eeae3f0f85ec318b91cb949c7e64c4e07a",
            5: "d1933ba3be72328b48f4e9b5443a54184e8c5db2d85d70c372ae77b2d3e3f2c5",
        }
        config = dict(initial_balance=100000, leverage=500, commission=0.0002, slippage=0.0001)
        fields = ("type", "time", "quantity", "price", "fee", "realizedPnL", "balance")
        for version, digest in expected.items():
            with self.subTest(version=version), redirect_stdout(io.StringIO()):
                engine = Engine(path, "M5", self.presets[version], config)
                engine.run()
                rows = [[trade[key] for key in fields] for trade in engine.broker.raw_trades]
                encoded = json.dumps(rows, separators=(",", ":")).encode()
                self.assertEqual(hashlib.sha256(encoded).hexdigest(), digest)

    def test_control_preserves_window_and_holding_period(self):
        rng = random.Random(1)
        for _ in range(100):
            first, second = sample_slots(rng, 36, 2, 18)
            self.assertGreaterEqual(first, 0)
            self.assertLess(second, 36)
            self.assertGreater(second - first, 18)
