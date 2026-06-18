import argparse
from engine.core import Engine

def main():
    parser = argparse.ArgumentParser(description="Backtest Engine CLI")
    parser.add_argument('--data', type=str, required=True, help="Path to the historical CSV data file.")
    parser.add_argument('--timeframe', type=str, default=None, help="Target timeframe (e.g. M1, M5, H1, D1).")
    parser.add_argument('--strategy', type=str, required=True, help="Path to the custom strategy Python file.")
    parser.add_argument('--config', type=str, default='config.json', help="Path to the config file (JSON).")
    parser.add_argument('-o', '--output', type=str, default=None, help="Path to export the session results as JSON.")
    
    args = parser.parse_args()
    
    import json
    import os
    config = {}
    if os.path.exists(args.config):
        with open(args.config, 'r') as f:
            config = json.load(f)
            
    if args.output:
        config['output_file'] = args.output
            
    try:
        engine = Engine(
            data_path=args.data,
            timeframe=args.timeframe,
            strategy_path=args.strategy,
            config=config
        )
        engine.run()
    except Exception as e:
        print(f"Error during backtest: {e}")

if __name__ == "__main__":
    main()
