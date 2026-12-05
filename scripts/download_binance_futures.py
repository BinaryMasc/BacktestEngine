#!/usr/bin/env python3
# author: Claude Fable 5.2
# hypothesis: Binance's public USDT-margined futures archives (perpetual klines and funding rates, quarterly delivery klines) are complete enough to backtest futures strategies with their carrying costs
# version: 1.1.0

"""Download USDT-M perpetual klines and funding rates from data.binance.vision.

Writes two CSVs per symbol under ``data/``:

* ``{symbol}_binance_perp_{interval}_{start}_to_{end}.csv``: timestamp (UTC bar start), open, high, low, close, volume
* ``{symbol}_binance_perp_funding_{start}_to_{end}.csv``: timestamp (UTC funding time), rate

Each archive is checked against its published SHA-256. Months before a symbol
was listed are skipped. A month whose monthly kline archive is not published
yet is filled from daily archives.

    .venv/bin/python scripts/download_binance_futures.py --symbols BTCUSDT ETHUSDT --start 2020-01 --end 2026-11

With ``--delivery`` it downloads the quarterly delivery contracts of each symbol
instead (``BTCUSDT_210326`` and so on, expiring 08:00 UTC on the last Friday of
March, June, September and December) and writes one file with a ``contract``
column holding the expiry date:

* ``{symbol}_binance_delivery_{interval}_{start}_to_{end}.csv``: timestamp, contract, open, high, low, close, volume

    .venv/bin/python scripts/download_binance_futures.py --delivery --symbols BTCUSDT --start 2021-01 --end 2026-11
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import urlopen
import zipfile

import pandas as pd

BASE = "https://data.binance.vision/data/futures/um"
ROOT = Path(__file__).resolve().parents[1]


def fetch(url, tries=5):
    """Bytes at ``url``, or None when the archive does not exist."""
    for attempt in range(tries):
        try:
            with urlopen(url, timeout=60) as response:
                return response.read()
        except HTTPError as error:
            if error.code == 404:
                return None
            if attempt == tries - 1:
                raise
        except OSError:
            if attempt == tries - 1:
                raise
        time.sleep(2 * (attempt + 1))


def archive(url):
    """The single CSV inside a checksum-verified zip, as a DataFrame, or None when missing."""
    payload = fetch(url)
    if payload is None:
        return None
    checksum = fetch(url + ".CHECKSUM")
    if checksum is None or hashlib.sha256(payload).hexdigest() != checksum.split()[0].decode():
        raise ValueError(f"Checksum mismatch or missing checksum: {url}")
    with zipfile.ZipFile(io.BytesIO(payload)) as bundle:
        raw = bundle.read(bundle.namelist()[0])
    header = 0 if raw[:1].isalpha() else None
    return pd.read_csv(io.BytesIO(raw), header=header)


def klines_month(symbol, interval, month):
    frame = archive(f"{BASE}/monthly/klines/{symbol}/{interval}/{symbol}-{interval}-{month}.zip")
    if frame is None:   # not published yet, or before listing: try the daily archives
        days = pd.date_range(f"{month}-01", periods=pd.Period(month).days_in_month, freq="D")
        parts = [archive(f"{BASE}/daily/klines/{symbol}/{interval}/{symbol}-{interval}-{day:%Y-%m-%d}.zip") for day in days]
        parts = [part for part in parts if part is not None]
        if not parts:
            return None
        frame = pd.concat(parts)
    frame = frame.iloc[:, :6]
    frame.columns = ["timestamp", "open", "high", "low", "close", "volume"]
    return frame


def funding_month(symbol, month):
    frame = archive(f"{BASE}/monthly/fundingRate/{symbol}/{symbol}-fundingRate-{month}.zip")
    if frame is None:
        return None
    frame = frame.iloc[:, [0, 2]]
    frame.columns = ["timestamp", "rate"]
    return frame


def quarterly_expiries(start, end):
    """Last Friday of each quarter-end month from ``start`` to two quarters past ``end``."""
    months = pd.period_range(start, pd.Period(end, freq="M") + 6, freq="M")
    return [max(day for day in pd.date_range(month.start_time, month.end_time) if day.weekday() == 4)
            for month in months if month.month % 3 == 0]


def delivery(symbol, interval, start, end):
    """Bars of every quarterly contract of ``symbol`` trading between ``start`` and ``end``, or None."""
    jobs = []
    for expiry in quarterly_expiries(start, end):
        last = expiry.to_period("M")
        months = [str(month) for month in pd.period_range(last - 7, last, freq="M") if start <= str(month) <= end]
        jobs += [(expiry, month) for month in months]
    with ThreadPoolExecutor(8) as pool:
        frames = list(pool.map(lambda job: klines_month(f"{symbol}_{job[0]:%y%m%d}", interval, job[1]), jobs))
    parts = [frame.assign(contract=f"{expiry:%Y-%m-%d}") for (expiry, _), frame in zip(jobs, frames) if frame is not None]
    if not parts:
        return None
    frame = pd.concat(parts)
    stamps = pd.to_datetime(frame["timestamp"].astype("int64"), unit="ms", utc=True)
    frame["timestamp"] = stamps.dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    frame = frame.drop_duplicates(["contract", "timestamp"]).sort_values(["contract", "timestamp"])
    return frame[["timestamp", "contract", "open", "high", "low", "close", "volume"]]


def save(parts, path, round_to=None):
    frame = pd.concat([part for part in parts if part is not None])
    stamps = pd.to_datetime(frame["timestamp"].astype("int64"), unit="ms", utc=True)
    if round_to:   # funding is stamped a few milliseconds after the hour
        stamps = stamps.dt.round(round_to)
    frame["timestamp"] = stamps.dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    frame = frame.drop_duplicates("timestamp").sort_values("timestamp")
    frame.to_csv(path, index=False)
    print(f"{path.name}: {len(frame)} rows, {frame.timestamp.iloc[0]} to {frame.timestamp.iloc[-1]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--symbols", nargs="+", required=True)
    parser.add_argument("--start", required=True, help="first month, YYYY-MM")
    parser.add_argument("--end", required=True, help="last month, YYYY-MM")
    parser.add_argument("--interval", default="1h")
    parser.add_argument("--out", default=str(ROOT / "data"))
    parser.add_argument("--delivery", action="store_true", help="download the quarterly delivery contracts instead of the perpetual")
    args = parser.parse_args()

    months = [str(period) for period in pd.period_range(args.start, args.end, freq="M")]
    out = Path(args.out)
    for symbol in args.symbols:
        if args.delivery:
            frame = delivery(symbol, args.interval, args.start, args.end)
            if frame is None:
                print(f"{symbol}: no delivery archives found")
                continue
            path = out / f"{symbol.lower()}_binance_delivery_{args.interval}_{args.start}_to_{args.end}.csv"
            frame.to_csv(path, index=False)
            print(f"{path.name}: {len(frame)} rows, {frame.contract.nunique()} contracts, {frame.timestamp.min()} to {frame.timestamp.max()}")
            continue
        with ThreadPoolExecutor(8) as pool:
            klines = list(pool.map(lambda month: klines_month(symbol, args.interval, month), months))
            funding = list(pool.map(lambda month: funding_month(symbol, month), months))
        if not any(part is not None for part in klines):
            print(f"{symbol}: no kline archives found")
            continue
        missing = [month for month, part in zip(months, funding) if part is None]
        if missing:
            print(f"{symbol}: no funding archive for {', '.join(missing)}")
        name = symbol.lower()
        save(klines, out / f"{name}_binance_perp_{args.interval}_{args.start}_to_{args.end}.csv")
        save(funding, out / f"{name}_binance_perp_funding_{args.start}_to_{args.end}.csv", round_to="1min")


if __name__ == "__main__":
    main()
