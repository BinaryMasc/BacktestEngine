#!/usr/bin/env python3
"""Run v2 scalp strategies and compare."""
import subprocess, json, os, time, sys

PROJECT = "/home/binary/Projects/BacktestEngine"
VENV = f"{PROJECT}/.venv/bin/python"
DATA = "data/btc_usdt_m1_jan2025-apr2026.csv"
TF = "M5"

strategies = [
    ("scalp_v2_breakout",  "V2 Breakout"),
    ("scalp_v2_bollinger", "V2 Bollinger MR"),
    ("scalp_v2_range",     "V2 Range-Bound"),
    ("scalp_v2_trend",     "V2 Trend Continuation"),
    ("scalp_v2_fade",      "V2 Volatility Fade"),
]

results = []
for fname, label in strategies:
    spath = f"scripts/{fname}.py"
    oj = f"results_{fname}.json"
    t0 = time.time()
    print(f"\n{'='*60}\n Running: {label}\n{'='*60}", flush=True)
    proc = subprocess.run([VENV, "main.py", "--data", DATA, "--timeframe", TF,
                           "--strategy", spath, "-o", oj],
                          cwd=PROJECT, capture_output=True, text=True, timeout=300)
    elapsed = time.time() - t0
    print(proc.stdout)
    if proc.stderr:
        print("STDERR:", proc.stderr[:300])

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
    rpt["file"] = fname
    rpt["time"] = round(elapsed, 1)
    results.append(rpt)

print("\n\n" + "="*90)
print(" V2 SCALP STRATEGIES — BTC/USDT M5 — 500x Leverage")
print("="*90)
print(f"{'Strategy':<28} {'Final Bal':>10} {'Return':>9} {'Trades':>7} {'Win%':>7} {'MaxDD':>8}")
print("-"*90)
for r in sorted(results, key=lambda x: x.get("ret", -999), reverse=True):
    print(f"{r['label']:<28} ${r.get('fb',0):>9,.2f} {r.get('ret',0):>8.2f}% {r.get('trades',0):>6} {r.get('wr',0):>6.1f}% {r.get('dd',0):>7.2f}%")
print("="*90)
