#!/usr/bin/env python3
"""Run all scalp strategies and produce a comparison report."""
import subprocess
import json
import os
import time

PROJECT = "/home/binary/Projects/BacktestEngine"
VENV_PYTHON = f"{PROJECT}/.venv/bin/python"
DATA = "data/btc_usdt_m1_jan2025-apr2026.csv"
TIMEFRAME = "M5"

strategies = [
    ("scalp_momentum",   "Momentum Breakout"),
    ("scalp_bollinger",  "Bollinger Bands MR"),
    ("scalp_volume",     "Volume Momentum"),
    ("scalp_adaptive",   "Adaptive ATR"),
    ("scalp_ensemble",   "Multi-Signal Ensemble"),
]

results = []

for fname, label in strategies:
    strategy_path = f"scripts/{fname}.py"
    output_json = f"results_{fname}.json"
    
    t0 = time.time()
    cmd = [
        VENV_PYTHON, "main.py",
        "--data", DATA,
        "--timeframe", TIMEFRAME,
        "--strategy", strategy_path,
        "-o", output_json,
    ]
    
    print(f"\n{'='*60}")
    print(f" Running: {label} ({fname})")
    print(f"{'='*60}")
    
    proc = subprocess.run(cmd, cwd=PROJECT, capture_output=True, text=True, timeout=300)
    elapsed = time.time() - t0
    
    print(proc.stdout)
    if proc.stderr:
        print("STDERR:", proc.stderr[:500])
    
    # Try to parse the output JSON for more detail
    if os.path.exists(os.path.join(PROJECT, output_json)):
        with open(os.path.join(PROJECT, output_json)) as f:
            data = json.load(f)
    else:
        data = {}
    
    # Parse key metrics from stdout
    report = {}
    for line in proc.stdout.split("\n"):
        line = line.strip()
        if "Final Balance:" in line:
            try:
                report["final_balance"] = float(line.split("$")[-1].strip())
            except:
                pass
        elif "Total Return:" in line:
            try:
                report["total_return"] = float(line.split(":")[-1].strip().replace("%", ""))
            except:
                pass
        elif "Total Trades:" in line:
            try:
                report["total_trades"] = int(line.split(":")[-1].strip())
            except:
                pass
        elif "Win Rate:" in line:
            try:
                report["win_rate"] = float(line.split(":")[-1].strip().replace("%", ""))
            except:
                pass
        elif "Max Drawdown:" in line:
            try:
                report["max_dd"] = float(line.split(":")[-1].strip().replace("%", ""))
            except:
                pass
    
    report["label"] = label
    report["file"] = fname
    report["elapsed_sec"] = round(elapsed, 1)
    results.append(report)

# Print comparison table
print("\n\n")
print("=" * 90)
print(" SCALP STRATEGY COMPARISON — BTC/USDT M5  (Jan 2025 – Apr 2026)")
print("=" * 90)
print(f"{'Strategy':<28} {'Final Bal':>10} {'Return':>9} {'Trades':>7} {'Win%':>7} {'MaxDD':>8}")
print("-" * 90)

for r in sorted(results, key=lambda x: x.get("total_return", -999), reverse=True):
    fb = r.get("final_balance", 0)
    tr = r.get("total_return", 0)
    tt = r.get("total_trades", 0)
    wr = r.get("win_rate", 0)
    dd = r.get("max_dd", 0)
    print(f"{r['label']:<28} ${fb:>9,.2f} {tr:>8.2f}% {tt:>6} {wr:>6.1f}% {dd:>7.2f}%")

print("=" * 90)
print(f"Initial Balance: $100,000.00")
print(f"Data: 139,324 M5 candles | BTC range: $60K – $126K")
print(f"Config: 500x leverage, 0.01% slippage, 0.02% commission")
print("=" * 90)
