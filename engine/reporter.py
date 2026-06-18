import json

class Reporter:
    def __init__(self, broker, initial_balance):
        self.broker = broker
        self.initial_balance = initial_balance

    def generate_report(self):
        trades = self.broker.trade_history
        final_balance = self.broker.current_balance
        
        total_trades = len(trades)
        winning_trades = len([t for t in trades if t['pnl'] > 0])
        losing_trades = len([t for t in trades if t['pnl'] <= 0])
        
        win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0.0
        
        total_return = ((final_balance - self.initial_balance) / self.initial_balance) * 100
        
        # Calculate Max Drawdown
        max_balance = self.initial_balance
        max_drawdown = 0.0
        
        for trade in trades:
            if trade['balance_after'] > max_balance:
                max_balance = trade['balance_after']
            else:
                drawdown = (max_balance - trade['balance_after']) / max_balance * 100
                if drawdown > max_drawdown:
                    max_drawdown = drawdown

        report = {
            "initial_balance": round(self.initial_balance, 2),
            "final_balance": round(final_balance, 2),
            "total_return_percent": round(total_return, 2),
            "total_trades": total_trades,
            "win_rate_percent": round(win_rate, 2),
            "winning_trades": winning_trades,
            "losing_trades": losing_trades,
            "max_drawdown_percent": round(max_drawdown, 2)
        }
        
        return report

    def print_report(self):
        report = self.generate_report()
        print("\n" + "="*40)
        print(" BACKTEST REPORT ".center(40, "="))
        print("="*40)
        print(f"Initial Balance: ${report['initial_balance']}")
        print(f"Final Balance:   ${report['final_balance']}")
        print(f"Total Return:    {report['total_return_percent']}%")
        print("-" * 40)
        print(f"Total Trades:    {report['total_trades']}")
        print(f"Win Rate:        {report['win_rate_percent']}%")
        print(f"Winning Trades:  {report['winning_trades']}")
        print(f"Max Drawdown:    {report['max_drawdown_percent']}%")
        print("="*40 + "\n")

    def export_json(self, filepath):
        # We need to strip "balance_after" from finished_pos for the final JSON
        # to exactly match the requested structure (though keeping it wouldn't hurt).
        finished_positions = []
        for p in self.broker.trade_history:
            clean_p = p.copy()
            clean_p.pop('balance_after', None)
            finished_positions.append(clean_p)
            
        export_data = {
            "backtest": {},
            "trade": {
                "initialBalance": self.initial_balance,
                "isFinished": True,
                "showStatsModal": True,
                "tradeHistory": self.broker.raw_trades,
                "finishedPositions": finished_positions
            }
        }
        
        with open(filepath, 'w') as f:
            json.dump(export_data, f, indent=2)
        print(f"Results exported to {filepath}")
