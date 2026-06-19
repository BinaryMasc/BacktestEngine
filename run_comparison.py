#!/usr/bin/env python3
"""Run best strategies with realistic scalp config (50x, 0.02% comm)."""
import subprocess, os, time

PROJECT = "/home/binary/Projects/BacktestEngine"
VENV = f"{PROJECT}/.venv/bin/python"
DATA = "data/btc_usdt_m1_jan2025-apr2026.csv"
CFG = "config_scalp.json"

strategies = [
    # Original v1 with fixes applied (run the ones that had any trades)
    ("scalp_bollinger",       "M5", "V1 Bollinger MR"),
    ("scalp_adaptive",        "M5", "V1 Adaptive ATR"),
    ("scalp_ensemble",        "M5", "V1 Ensemble"),
    # v2 corrected
    ("scalp_v2_fade",         "M5", "V2 Vol Fade"),
    ("scalp_v2_trend",        "M5", "V2 Trend"),
    ("scalp_v2_range",        "M5", "V2 Range"),
    # v3 fixed-size
    ("scalp_v3_trend",        "M5", "V3 Trend-Pullback"),
    ("scalp_v3_range",        "M5", "V3 Range"),
    ("scalp_v3_breakout",     "M5", "V3 Breakout"),
    # v4 M1
    ("scalp_v4_m1_trend",     "M1", "V4 M1 Trend"),
    ("scalp_v4_m1_range",     "M1", "V4 M1 Range"),
]

results = []
for fname, tf, label in strategies:
    spath = f"scripts/{fname}.py"
    t0 = time.time()
    print(f"\n{'='*60}\n {label} ({tf})\n{'='*60}", flush=True)
    proc = subprocess.run([VENV, "main.py", "--data", DATA, "--timeframe", tf,
                           "--strategy", spath, "--config", CFG,
                           "-o", f"results_cmp_{fname}.json"],
                          cwd=PROJECT, capture_output=True, text=True, timeout=300)
    elapsed = time.time() - t0
    
    # Only show key lines
    for line in proc.stdout.split("\n"):
        if any(kw in line for kw in ["Balance:", "Return:", "Trades:", "Win Rate:", "Max Drawdown"]):
            print(line)
    
    rpt = {}
    for line in proc.stdout.split("\n"):
        line = line.strip()
        if "Final Balance:" in line:
            try: rpt["fb"] = float(line.split("$")[-1])
            except: pass
        elif "Total Return:" in line:
            try: rpt["ret"] = float(line.split(":")[-1].replace("%",""))
            except: pass
        elif "Total Trades:" in line:
            try: rpt["trades"] = int(line.split(":")[-1])
            except: pass
        elif "Win Rate:" in line:
            try: rpt["wr"] = float(line.split(":")[-1].replace("%",""))
            except: pass
        elif "Max Drawdown:" in line:
            try: rpt["dd"] = float(line.split(":")[-1].replace("%",""))
            except: pass
    rpt["label"] = label
    rpt["tf"] = tf
    rpt["file"] = fname
    rpt["time"] = round(elapsed, 1)
    results.append(rpt)

print("\n\n" + "="*95)
print(" SCALP STRATEGY COMPARISON — 50x Lev, 0.02% Comm — BTC Jan25-Apr26")
print("="*95)
print(f"{'Strategy':<28} {'TF':>4} {'Final Bal':>10} {'Return':>9} {'Trades':>7} {'Win%':>7} {'MaxDD':>8}")
print("-"*95)
for r in sorted(results, key=lambda x: x.get("ret", -999), reverse=True):
    print(f"{r['label']:<28} {r['tf']:>4} ${r.get('fb',0):>9,.2f} {r.get('ret',0):>8.2f}% {r.get('trades',0):>6} {r.get('wr',0):>6.1f}% {r.get('dd',0):>7.2f}%")
print("="*95)
print("Config: $10K initial, 50x leverage, 0.005% slippage, 0.02% commission")
print("="*95)
