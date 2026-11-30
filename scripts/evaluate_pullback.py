"""Forward evaluation of the frozen V5 rule and a paired time-of-day control."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
from statistics import median

import pandas as pd

from engine.broker import Broker
from engine.core import Engine


STRATEGY = Path(__file__).resolve().parents[1] / "strategies" / "pullback.py"
BAR = pd.Timedelta(minutes=5)
TRIALS = 500
SEED = 20260429


def sample_slots(rng, available, count, hold):
    """Uniformly sample feasible entries with at least one flat bar between trades."""
    compressed = sorted(rng.sample(range(available - hold * (count - 1)), count))
    return [slot + i * hold for i, slot in enumerate(compressed)]


def compare(data_path, commission):
    config = dict(initial_balance=100000, leverage=500, slippage=0.0001, commission=commission)
    engine = Engine(data_path, "M5", STRATEGY, config)
    bars = engine.data_loader.data
    if (bars.index[0] < pd.Timestamp("2026-05-01", tz="UTC")
            or bars.index[0] != bars.index[0].normalize()
            or bars.index[-1] + BAR != (bars.index[-1] + BAR).normalize()
            or not bars.index.to_series().diff().dropna().eq(BAR).all()):
        raise ValueError("Use contiguous, full UTC days starting after April 2026 selection data.")
    actual = engine.run()
    rule = engine.strategy
    if engine.broker.rejected_orders:
        raise ValueError("This paired comparison requires every requested order to fill.")
    daily_counts = Counter()
    pnl_by_month = defaultdict(float)
    for trade in engine.broker.trade_history:
        start = pd.Timestamp(trade["openTime"], unit="s", tz="UTC")
        end = pd.Timestamp(trade["closeTime"], unit="s", tz="UTC")
        if end - start != rule.HOLD_BARS * BAR:
            raise ValueError("All comparison trades must have the frozen holding duration.")
        daily_counts[start.normalize()] += 1
        pnl_by_month[start.strftime("%Y-%m")] += trade["pnl"]

    # Match the actual trading dates and counts. The control tests timing within
    # the window, conditional on the days V5 chose. It is a retrospective control.
    offsets = [i + 1 for i in range(288) if (i // 12) in rule.ENTRY_HOURS_UTC]
    if offsets != list(range(offsets[0], offsets[-1] + 1)):
        raise ValueError("The paired timing control requires a contiguous UTC window.")
    opens = bars.open.to_numpy()
    day_windows = [(bars.index.get_loc(day) + offsets[0], count, day.strftime("%Y-%m"))
                   for day, count in sorted(daily_counts.items())]
    months = sorted(set(bars.index.strftime("%Y-%m")))
    control_months = {month: [] for month in months}
    totals = []
    rng = random.Random(SEED)
    for _ in range(TRIALS):
        broker = Broker(**config)
        monthly = defaultdict(float)
        for first, count, month in day_windows:
            for slot in sample_slots(rng, len(offsets), count, rule.HOLD_BARS):
                entry = first + slot
                exit_bar = entry + rule.HOLD_BARS
                broker.update_price(opens[entry], bars.index[entry])
                broker.buy(size=1)
                if not broker.execute_pending_order():
                    raise ValueError("Control order could not fill under the frozen account settings.")
                broker.update_price(opens[exit_bar], bars.index[exit_bar])
                broker.close_position_at_market()
                monthly[month] += broker.trade_history[-1]["pnl"]
        totals.append(broker.cash - broker.initial_balance)
        for month in months:
            control_months[month].append(monthly[month])
    actual_pnl = engine.broker.cash - engine.broker.initial_balance
    return {
        "metadata": engine.reporter.metadata, "parameters": {
            "lookbackBars": rule.LOOKBACK_BARS, "threshold": rule.RETURN_THRESHOLD,
            "holdBars": rule.HOLD_BARS, "signalBarStartHoursUTC": sorted(rule.ENTRY_HOURS_UTC)},
        "start": str(bars.index[0]), "endExclusive": str(bars.index[-1] + BAR),
        "report": actual, "controlTrials": TRIALS, "seed": SEED,
        "controlMedianNetPnl": median(totals),
        "controlsBeaten": sum(actual_pnl > value for value in totals),
        "monthly": {month: {"netPnl": pnl_by_month[month],
                            "controlMedianNetPnl": median(control_months[month])} for month in months},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    scenarios = [compare(args.data, commission) for commission in (0.0002, 0.0004)]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(scenarios, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
