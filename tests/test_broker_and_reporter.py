import unittest

from engine.broker import Broker
from engine.reporter import Reporter


class BrokerAndReporterTests(unittest.TestCase):
    def test_finished_position_pnl_includes_both_commissions(self):
        broker = Broker(initial_balance=100, commission=0.10)
        broker.update_price(100, "2025-01-01T00:00:00Z")
        broker.buy(size=0.1)
        broker.update_price(100, "2025-01-01T00:01:00Z")
        self.assertTrue(broker.execute_pending_order())
        broker.update_price(115, "2025-01-01T00:02:00Z")
        self.assertTrue(broker.close_position_at_market())

        position = broker.trade_history[0]
        report = Reporter(broker, 100).generate_report()

        self.assertAlmostEqual(broker.current_balance, 99.35)
        self.assertAlmostEqual(position["pnl"], -0.65)
        self.assertAlmostEqual(sum(trade["realizedPnL"] for trade in broker.raw_trades), -0.65)
        self.assertEqual(report["winning_trades"], 0)
        self.assertEqual(report["losing_trades"], 1)

    def test_drawdown_uses_marked_to_market_equity(self):
        broker = Broker(initial_balance=1000)
        reporter = Reporter(broker, 1000)

        broker.update_price(100, "2025-01-01T00:00:00Z")
        reporter.record_equity(broker.current_time)
        broker.buy(size=1)
        broker.update_price(100, "2025-01-01T00:01:00Z")
        broker.execute_pending_order()
        broker.update_price(50, "2025-01-01T00:01:00Z")
        reporter.record_equity(broker.current_time)
        broker.update_price(100, "2025-01-01T00:02:00Z")
        broker.close_position_at_market()
        reporter.record_equity(broker.current_time)

        self.assertEqual(reporter.generate_report()["max_drawdown_percent"], 5.0)

    def test_invalid_order_and_configuration_values_are_rejected(self):
        with self.assertRaises(ValueError):
            Broker(leverage=0)
        with self.assertRaises(ValueError):
            Broker(commission=1)

        broker = Broker()
        broker.update_price(100, "2025-01-01T00:00:00Z")
        with self.assertRaises(ValueError):
            broker.buy(size=-1)

