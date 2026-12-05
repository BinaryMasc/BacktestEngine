# author: Claude Opus 5.5
# hypothesis: n/a (tooling) - the dashboard runner, stats and server stay consistent with the engine
# version: 1.0.0

import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from dashboard import catalog
from dashboard.runner import SelectedClassEngine
from engine.core import Engine

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE = PROJECT_ROOT / "examples/sample_ohlcv_m1.csv"
VERSIONED = b"""# author: test
# hypothesis: buying on bar 2 beats buying on bar 3
# version: 0.1.0
from strategies.base import BaseStrategy

class Base(BaseStrategy):
    ENTRY_BAR = 2
    def __init__(self, broker):
        super().__init__(broker)
        self.n = 0
    def update(self, candle):
        self.n += 1
        if self.n == self.ENTRY_BAR:
            self.broker.buy(1)
        elif self.n == self.ENTRY_BAR + 3:
            self.broker.close_position()

class Later(Base):
    ENTRY_BAR = 3

Strategy = Base
"""


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.strategy = self.dir / "versions.py"
        self.strategy.write_bytes(VERSIONED)

    def tearDown(self):
        self.tmp.cleanup()

    def run_engine(self, cls, name):
        out = self.dir / f"{name}.json"
        engine_cls = SelectedClassEngine if cls else Engine
        kwargs = {"class_name": cls, "symbol": "test/usd"} if cls else {}
        engine_cls(str(SAMPLE), "M1", str(self.strategy), {"output_file": str(out)}, **kwargs).run()
        return json.loads(out.read_text())

    def test_runner_selects_named_class_and_matches_engine_for_export(self):
        default = self.run_engine(None, "default")
        selected = self.run_engine("Base", "base")
        later = self.run_engine("Later", "later")
        self.assertEqual(default["trade"]["tradeHistory"], selected["trade"]["tradeHistory"])
        self.assertEqual(selected["backtest"]["metadata"]["strategyClass"], "Base")
        self.assertEqual(selected["backtest"]["metadata"]["symbol"], "test/usd")
        self.assertGreater(later["trade"]["tradeHistory"][0]["time"], default["trade"]["tradeHistory"][0]["time"])

    def test_strategy_parsing_reads_header_classes_and_inherited_params(self):
        info = catalog.parse_strategy_file(self.strategy)
        self.assertEqual(info["header"]["version"], "0.1.0")
        self.assertTrue(info["headerComplete"])
        self.assertEqual(info["exported"], "Base")
        params = {c["name"]: c["params"] for c in info["classes"]}
        self.assertEqual(params, {"Base": {"ENTRY_BAR": 2}, "Later": {"ENTRY_BAR": 3}})

    def test_stats_agree_with_report(self):
        data = self.run_engine("Base", "stats")
        detail = catalog.compute_stats(data)
        trades = detail["stats"]["trades"]
        self.assertEqual(trades["count"], data["backtest"]["report"]["total_trades"])
        net = data["backtest"]["report"]["final_balance"] - data["backtest"]["report"]["initial_balance"]
        self.assertAlmostEqual(trades["netPnl"], net, places=2)
        self.assertTrue(all(point[1] <= 0 for point in detail["series"]["drawdown"]))

    def test_symbol_inference(self):
        self.assertEqual(catalog.symbol_from_filename("btcusdt_binance_m1_2026_05_to_10.csv"), "BTCUSDT")
        self.assertEqual(catalog.symbol_from_filename("btc_usdt_m1_jan2025-apr2026.csv"), "BTCUSDT")
        self.assertEqual(catalog.normalize_symbol("BTC/USDT"), "BTCUSDT")

    def test_paths_outside_project_are_refused(self):
        with self.assertRaises(catalog.PathError):
            catalog.resolve_project_path("../../etc/passwd")

    def test_server_rejects_foreign_host_and_origin(self):
        from http.server import ThreadingHTTPServer
        from dashboard.server import Handler

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with urlopen(f"{base}/api/jobs") as response:
                self.assertEqual(json.loads(response.read()), [])
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(f"{base}/api/jobs", headers={"Host": "evil.example"}))
            self.assertEqual(caught.exception.code, 403)
            caught.exception.close()
            post = Request(f"{base}/api/tests", data=b"{}", method="POST",
                           headers={"Content-Type": "application/json", "Origin": "http://evil.example"})
            with self.assertRaises(HTTPError) as caught:
                urlopen(post)
            self.assertEqual(caught.exception.code, 403)
            caught.exception.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
