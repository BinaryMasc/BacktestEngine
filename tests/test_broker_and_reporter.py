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

    def test_resize_trades_only_the_difference_and_keeps_the_position_record_whole(self):
        broker = Broker(initial_balance=1000, leverage=2, commission=0.01)
        broker.update_price(100, "2025-01-01T00:00Z")
        self.assertFalse(broker.resize_position(2))          # nothing to resize
        broker.buy(size=2)
        self.assertTrue(broker.execute_pending_order())      # fee 2
        broker.update_price(110, "2025-01-01T00:01Z")
        self.assertTrue(broker.resize_position(4))
        self.assertTrue(broker.execute_pending_order())      # buys 2 at 110, fee 2.2
        self.assertEqual(broker.position.size, 4)
        self.assertAlmostEqual(broker.position.entry_price, 105)
        broker.update_price(120, "2025-01-01T00:02Z")
        self.assertTrue(broker.resize_position(1))
        self.assertTrue(broker.execute_pending_order())      # sells 3 at 120: +45, fee 3.6
        self.assertEqual(broker.position.size, 1)
        self.assertAlmostEqual(broker.cash, 1000 - 2 - 2.2 + 45 - 3.6)
        broker.update_price(100, "2025-01-01T00:03Z")
        self.assertTrue(broker.close_position_at_market())   # sells 1 at 100: -5, fee 1

        position = broker.trade_history[0]
        self.assertAlmostEqual(broker.current_balance, 1000 - 2 - 2.2 + 45 - 3.6 - 5 - 1)
        self.assertAlmostEqual(position["grossPnl"], 40)
        self.assertAlmostEqual(position["pnl"], broker.current_balance - 1000)
        self.assertAlmostEqual(sum(trade["realizedPnL"] for trade in broker.raw_trades), position["pnl"])
        self.assertEqual([trade["quantity"] for trade in broker.raw_trades], [2, 2, 3, 1])
        self.assertEqual(position["resizes"], 2)

    def test_resize_beyond_the_margin_is_rejected_and_leaves_the_position(self):
        broker = Broker(initial_balance=100, leverage=2)
        broker.update_price(100, "2025-01-01T00:00Z")
        broker.buy(size=1)
        broker.execute_pending_order()
        self.assertTrue(broker.resize_position(3))
        self.assertFalse(broker.execute_pending_order())
        self.assertEqual(broker.position.size, 1)
        self.assertEqual(broker.rejected_orders[0]["type"], "resize")

    def test_fraction_reserves_fees_at_gapped_fill_and_explicit_size_wins(self):
        broker = Broker(initial_balance=100, commission=0.01, entry_equity_fraction=1)
        broker.update_price(100, "2025-01-01T00:00Z")
        broker.buy()
        broker.update_price(150, "2025-01-01T00:01Z")
        self.assertTrue(broker.execute_pending_order())
        self.assertAlmostEqual(broker.position.size, 100 / 1.01 / 150)
        broker.close_position_at_market()
        broker.sell(size=0.1)
        self.assertTrue(broker.execute_pending_order())
        self.assertEqual(broker.position.size, 0.1)

    def test_maintenance_cancels_pending_order_and_realizes_gap_loss(self):
        for side, gap in [("buy", 80), ("sell", 120)]:
            with self.subTest(side=side):
                broker = Broker(initial_balance=100, leverage=10, maintenance_margin_rate=0.05)
                broker.update_price(100, "2025-01-01T00:00Z")
                getattr(broker, side)(size=6)
                broker.execute_pending_order()
                self.assertFalse(broker.check_maintenance())
                broker.close_position()
                broker.update_price(gap, "2025-01-01T00:01Z")
                self.assertTrue(broker.check_maintenance())
                self.assertFalse(broker.has_pending_order())
                self.assertFalse(broker.has_open_position())
                self.assertEqual(broker.liquidations, 1)
                self.assertEqual(broker.cash, -20)
                self.assertEqual(broker.trade_history[0]["exitReason"], "maintenance")
                broker.buy(size=1)
                self.assertFalse(broker.execute_pending_order())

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

