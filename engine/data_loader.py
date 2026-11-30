"""Validated OHLCV CSV loading and conservative fixed-timeframe resampling."""

import hashlib
import math
from pathlib import Path

import pandas as pd
from pandas.tseries.frequencies import to_offset


TIMEFRAME_ALIASES = {
    "M1": "1min",
    "M5": "5min",
    "M15": "15min",
    "M30": "30min",
    "H1": "1h",
    "H4": "4h",
    "D1": "1D",
}


def file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


OHLCV_AGG = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}


class DataLoader:
    """Load one chronological, UTC OHLCV series from a CSV file."""

    def __init__(self, data_path, timeframe=None, *, source_timeframe=None, session_calendar=None,
                 timestamp_unit=None):
        self.data_path = data_path
        self.timeframe = timeframe
        self.source_timeframe = source_timeframe
        self.session_calendar = session_calendar
        self.timestamp_unit = timestamp_unit
        self.data_digest = file_digest(data_path)
        self.calendar_digest = file_digest(session_calendar) if session_calendar else None
        self.session_closes = {}
        self.data = self._load_and_resample()

    @staticmethod
    def _parse_timeframe(timeframe):
        if not isinstance(timeframe, str) or not timeframe.strip():
            raise ValueError("timeframe must be a non-empty string when supplied.")

        requested = timeframe.strip()
        pandas_timeframe = TIMEFRAME_ALIASES.get(requested.upper(), requested)
        try:
            offset = to_offset(pandas_timeframe)
            duration = pd.Timedelta(offset.nanos, unit="ns")
        except (TypeError, ValueError) as error:
            raise ValueError(
                "timeframe must be a fixed pandas offset such as M5, H1, 15min, or 1h."
            ) from error

        if duration <= pd.Timedelta(0):
            raise ValueError("timeframe must be greater than zero.")
        return pandas_timeframe, duration

    @staticmethod
    def _validate_numeric_data(df):
        numeric_columns = ["open", "high", "low", "close", "volume"]
        for column in numeric_columns:
            try:
                df[column] = pd.to_numeric(df[column], errors="raise")
            except (TypeError, ValueError) as error:
                raise ValueError(f"Column '{column}' must contain numeric values.") from error

        if df[numeric_columns].isna().any().any():
            raise ValueError("OHLCV columns cannot contain missing values.")
        if not df[numeric_columns].apply(lambda series: series.map(math.isfinite)).all().all():
            raise ValueError("OHLCV columns must contain finite values.")
        if (df[["open", "high", "low", "close"]] <= 0).any().any():
            raise ValueError("Open, high, low, and close prices must be greater than zero.")
        if (df["volume"] < 0).any():
            raise ValueError("Volume cannot be negative.")

        highest_trade_price = df[["open", "close"]].max(axis=1)
        lowest_trade_price = df[["open", "close"]].min(axis=1)
        if (df["high"] < highest_trade_price).any() or (df["low"] > lowest_trade_price).any():
            raise ValueError("Each candle must satisfy low <= open/close <= high.")
        if (df["low"] > df["high"]).any():
            raise ValueError("Each candle must satisfy low <= high.")

    @staticmethod
    def _infer_source_interval(index):
        differences = index.to_series().diff().dropna()
        if differences.empty:
            raise ValueError("At least two rows are required when resampling data.")
        source_interval = differences.mode().min()
        if source_interval <= pd.Timedelta(0):
            raise ValueError("CSV timestamps must be strictly increasing.")
        return source_interval

    def _load_and_resample(self):
        print(f"Loading data from {self.data_path}...")
        df = pd.read_csv(self.data_path, low_memory=False)
        if df.empty:
            raise ValueError("CSV contains no market-data rows.")

        df.columns = [str(column).lower().strip() for column in df.columns]
        if df.columns.duplicated().any():
            raise ValueError("CSV contains duplicate column names after normalization.")

        time_columns = ("timestamp", "date", "time", "datetime")
        time_column = next((column for column in time_columns if column in df.columns), None)
        if time_column is None:
            raise ValueError("CSV requires one timestamp column: timestamp, date, time, or datetime.")

        required_columns = ["open", "high", "low", "close"]
        missing_columns = [column for column in required_columns if column not in df.columns]
        if missing_columns:
            raise ValueError(f"CSV is missing required column(s): {', '.join(missing_columns)}.")
        if "volume" not in df.columns:
            df["volume"] = 0.0

        numeric_time = pd.api.types.is_numeric_dtype(df[time_column])
        if numeric_time and self.timestamp_unit not in ("s", "ms", "us", "ns"):
            raise ValueError("Numeric timestamps require timestamp_unit (s, ms, us or ns).")
        if self.timestamp_unit is not None and not numeric_time:
            raise ValueError("timestamp_unit requires numeric timestamps.")
        try:
            timestamps = pd.to_datetime(df[time_column], unit=self.timestamp_unit, errors="raise", utc=True)
        except (TypeError, ValueError) as error:
            raise ValueError(f"Column '{time_column}' contains invalid timestamps.") from error
        if timestamps.isna().any():
            raise ValueError(f"Column '{time_column}' contains missing timestamps.")
        if timestamps.duplicated().any():
            raise ValueError("CSV contains duplicate timestamps.")
        if not timestamps.is_monotonic_increasing:
            raise ValueError("CSV timestamps must be sorted in strictly increasing order.")

        df[time_column] = timestamps
        df.set_index(time_column, inplace=True)
        df = df[required_columns + ["volume"]].copy()
        self._validate_numeric_data(df)

        if self.source_timeframe:
            _, self.source_interval = self._parse_timeframe(self.source_timeframe)
        elif len(df) > 1 or self.timeframe:
            self.source_interval = self._infer_source_interval(df.index)
        else:
            self.source_interval = pd.Timedelta(0)

        self.bar_duration = self.source_interval
        if not self.timeframe:
            if self.session_calendar:
                raise ValueError("session_calendar requires a daily target timeframe.")
            # Irregular as-is data can start a new bar before the inferred duration.
            ends = df.index[:-1] + self.bar_duration
            overlaps = ends > df.index[1:]
            if self.source_timeframe and overlaps.any():
                raise ValueError("Source bars overlap the declared source_timeframe.")
            self.session_closes.update(zip(df.index[:-1][overlaps], df.index[1:][overlaps]))
            return df

        pandas_timeframe, target_duration = self._parse_timeframe(self.timeframe)
        self.bar_duration = target_duration
        source_interval = self.source_interval
        if self.session_calendar:
            if target_duration != pd.Timedelta(days=1):
                raise ValueError("session_calendar requires a daily target timeframe.")
            return self._session_bars(df)
        origin = df.index[0].normalize()
        if ((df.index - origin) % source_interval != pd.Timedelta(0)).any():
            raise ValueError("A timestamp falls outside the source interval grid.")
        expected_rows, remainder = divmod(target_duration, source_interval)
        if expected_rows < 1:
            raise ValueError("Target timeframe cannot be smaller than the source candle interval.")
        if remainder:
            raise ValueError("Target timeframe must be a whole multiple of the source candle interval.")

        print(f"Resampling data to {self.timeframe}...")
        groups = df.resample(pandas_timeframe, label="left", closed="left", origin=origin)
        resampled = groups.agg(OHLCV_AGG)
        complete_bars = groups.size() == expected_rows
        resampled = resampled.loc[complete_bars].dropna()
        if resampled.empty:
            raise ValueError("No complete bars remain after resampling.")
        return resampled

    def _session_bars(self, df):
        schedule = pd.read_csv(self.session_calendar)
        starts = pd.DatetimeIndex(pd.to_datetime(schedule["open"], utc=True))
        ends = pd.DatetimeIndex(pd.to_datetime(schedule["close"], utc=True))
        if (starts.hasnans or ends.hasnans or (ends <= starts).any()
                or (starts[1:] < ends[:-1]).any()):
            raise ValueError("Session intervals must be sorted, positive and non-overlapping.")
        if ((ends - starts) % self.source_interval != pd.Timedelta(0)).any():
            raise ValueError("Session lengths must be multiples of the source interval.")
        sessions = pd.IntervalIndex.from_arrays(starts, ends, closed="left")
        codes = sessions.get_indexer(df.index)
        selected = df.loc[codes >= 0]
        codes = codes[codes >= 0]
        if ((selected.index - starts.take(codes)) % self.source_interval != pd.Timedelta(0)).any():
            raise ValueError("A timestamp falls outside the session grid.")
        groups = selected.groupby(codes)
        counts = groups.size()
        ids = counts.index.to_numpy(dtype=int)
        expected = (ends.take(ids) - starts.take(ids)) // self.source_interval
        complete = ids[counts.to_numpy() == expected]
        if not len(complete):
            raise ValueError("No complete scheduled sessions remain.")
        bars = groups.agg(OHLCV_AGG).loc[complete]
        bars.index = starts.take(complete)
        self.session_closes = dict(zip(bars.index, ends.take(complete)))
        return bars

    def close_time(self, start):
        if start in self.session_closes:
            return self.session_closes[start]
        return start + self.bar_duration

    def get_iterator(self):
        """Yield each validated candle as a pandas Series in chronological order."""
        for _, candle in self.data.iterrows():
            yield candle
