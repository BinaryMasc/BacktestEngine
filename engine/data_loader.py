"""Validated OHLCV CSV loading and conservative fixed-timeframe resampling."""

import math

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


class DataLoader:
    """Load one chronological, UTC OHLCV series from a CSV file."""

    def __init__(self, data_path, timeframe=None):
        self.data_path = data_path
        self.timeframe = timeframe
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
        source_interval = differences.median()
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

        try:
            timestamps = pd.to_datetime(df[time_column], errors="raise", utc=True)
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

        if not self.timeframe:
            return df

        pandas_timeframe, target_duration = self._parse_timeframe(self.timeframe)
        source_interval = self._infer_source_interval(df.index)
        ratio = target_duration / source_interval
        if ratio < 1:
            raise ValueError("Target timeframe cannot be smaller than the source candle interval.")
        expected_rows = round(ratio)
        if not math.isclose(ratio, expected_rows, rel_tol=0, abs_tol=1e-9):
            raise ValueError("Target timeframe must be a whole multiple of the source candle interval.")

        print(f"Resampling data to {self.timeframe}...")
        resample_kwargs = {"label": "left", "closed": "left"}
        resampled = df.resample(pandas_timeframe, **resample_kwargs).agg(
            {
                "open": "first",
                "high": "max",
                "low": "min",
                "close": "last",
                "volume": "sum",
            }
        )
        source_rows = df["close"].resample(pandas_timeframe, **resample_kwargs).count()
        complete_bars = source_rows >= expected_rows
        resampled = resampled.loc[complete_bars].dropna()
        if resampled.empty:
            raise ValueError("No complete bars remain after resampling.")
        return resampled

    def get_iterator(self):
        """Yield each validated candle as a pandas Series in chronological order."""
        for _, candle in self.data.iterrows():
            yield candle
