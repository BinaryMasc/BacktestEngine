"""Performance reporting for a completed backtest."""

import json
import math
from pathlib import Path

from engine.broker import _time_to_unix


class Reporter:
    def __init__(self, broker, initial_balance):
        self.broker = broker
        self.initial_balance = float(initial_balance)
        self.equity_curve = []
        self.metadata = {}

    def record_equity(self, timestamp):
        """Record marked-to-market equity once for each processed candle."""
        equity = float(self.broker.current_balance)
        if not math.isfinite(equity):
            raise ValueError("Account equity became non-finite.")
        point = {"time": _time_to_unix(timestamp), "equity": equity}
        if self.equity_curve and self.equity_curve[-1]["time"] == point["time"]:
            self.equity_curve[-1] = point
        else:
            self.equity_curve.append(point)

    def generate_report(self):
        positions = self.broker.trade_history
        final_balance = self.broker.current_balance
        total_trades = len(positions)
        winning_trades = sum(position["pnl"] > 0 for position in positions)
        losing_trades = sum(position["pnl"] < 0 for position in positions)
        win_rate = winning_trades / total_trades * 100 if total_trades else 0.0
        total_return = (final_balance - self.initial_balance) / self.initial_balance * 100

        peak_equity = self.initial_balance
        max_drawdown = 0.0
        for point in self.equity_curve:
            equity = point["equity"]
            peak_equity = max(peak_equity, equity)
            drawdown = (peak_equity - equity) / peak_equity * 100
            max_drawdown = max(max_drawdown, drawdown)

        return {
            "initial_balance": round(self.initial_balance, 2),
            "final_balance": round(final_balance, 2),
            "total_return_percent": round(total_return, 4),
            "total_trades": total_trades,
            "win_rate_percent": round(win_rate, 2),
            "flat_trades": total_trades - winning_trades - losing_trades,
            "peak_entry_leverage": round(self.broker.peak_entry_leverage, 6),
            "liquidations": self.broker.liquidations,
            "funding_paid": round(self.broker.funding_paid, 6),
            "winning_trades": winning_trades,
            "losing_trades": losing_trades,
            "max_drawdown_percent": round(max_drawdown, 4),
            "rejected_orders": len(self.broker.rejected_orders),
        }

    def print_report(self, report=None):
        report = report or self.generate_report()
        print("\n" + "=" * 44)
        print(" BACKTEST REPORT ".center(44, "="))
        print("=" * 44)
        print(f"Initial Balance: ${report['initial_balance']:,.2f}")
        print(f"Final Balance:   ${report['final_balance']:,.2f}")
        print(f"Total Return:    {report['total_return_percent']:.4f}%")
        print("-" * 44)
        print(f"Total Trades:    {report['total_trades']}")
        print(f"Win Rate:        {report['win_rate_percent']:.2f}%")
        print(f"Winning Trades:  {report['winning_trades']}")
        print(f"Losing Trades:   {report['losing_trades']}")
        print(f"Max Drawdown:    {report['max_drawdown_percent']:.4f}%")
        print(f"Rejected Orders: {report['rejected_orders']}")
        print("=" * 44 + "\n")

    def export_json(self, filepath):
        """Export the report, equity curve, fills, positions, and rejections."""
        finished_positions = []
        for position in self.broker.trade_history:
            clean_position = position.copy()
            clean_position.pop("balance_after", None)
            finished_positions.append(clean_position)

        export_data = {
            "schemaVersion": 1,
            "backtest": {
                "metadata": self.metadata,
                "report": self.generate_report(),
                "equityCurve": self.equity_curve,
            },
            "trade": {
                "initialBalance": self.initial_balance,
                "isFinished": True,
                "tradeHistory": self.broker.raw_trades,
                "finishedPositions": finished_positions,
                "rejectedOrders": self.broker.rejected_orders,
            },
        }

        output_path = Path(filepath)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as file:
            json.dump(export_data, file, indent=2, allow_nan=False)
        print(f"Results exported to {output_path}")
