import tempfile
import unittest
from pathlib import Path

from engine.data_loader import DataLoader


def csv_rows(count, include_volume=True):
    header = "timestamp,open,high,low,close"
    if include_volume:
        header += ",volume"
    rows = [header]
    for minute in range(count):
        row = f"2025-01-01T00:{minute:02d}:00Z,{100 + minute},{102 + minute},{99 + minute},{101 + minute}"
        if include_volume:
            row += ",1000"
        rows.append(row)
    return "\n".join(rows)


class DataLoaderTests(unittest.TestCase):
    def test_seven_minute_bars_keep_the_legacy_midnight_origin(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.csv"
            path.write_text(csv_rows(14))
            data = DataLoader(path, "7min").data
            roundtrip_path = Path(directory) / "seven-minute.csv"
            data.to_csv(roundtrip_path)
            roundtrip = DataLoader(roundtrip_path, "14min").data

        self.assertEqual(data.index.strftime("%H:%M").tolist(), ["00:00", "00:07"])
        self.assertEqual(data["close"].tolist(), [107, 114])
        self.assertEqual(roundtrip.index.strftime("%H:%M").tolist(), ["00:00"])
        self.assertEqual(roundtrip.iloc[0]["close"], 114)

    def test_resampling_drops_an_incomplete_terminal_bar(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.csv"
            path.write_text(csv_rows(9), encoding="utf-8")

            data = DataLoader(path, "M5").data

        self.assertEqual(len(data), 1)
        self.assertEqual(data.iloc[0]["open"], 100)
        self.assertEqual(data.iloc[0]["close"], 105)

    def test_off_grid_replacement_cannot_complete_a_bar(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.csv"
            path.write_text(csv_rows(10).replace("00:01:00Z", "00:00:30Z"))
            with self.assertRaisesRegex(ValueError, "grid"):
                DataLoader(path, "M5")

    def test_short_daily_session_uses_scheduled_close(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.csv"
            path.write_text(csv_rows(9))
            calendar = Path(directory) / "sessions.csv"
            calendar.write_text("open,close\n2025-01-01T00:00Z,2025-01-01T00:05Z\n"
                                "2025-01-01T00:05Z,2025-01-01T00:10Z\n")
            loader = DataLoader(path, "D1", session_calendar=calendar)
            self.assertEqual(len(loader.data), 1)
            self.assertEqual(loader.close_time(loader.data.index[0]).minute, 5)
            self.assertEqual(loader.data.iloc[0]["close"], 105)

    def test_volume_is_optional_and_timestamps_are_utc(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.csv"
            path.write_text(csv_rows(2, include_volume=False), encoding="utf-8")

            data = DataLoader(path).data

        self.assertEqual(data["volume"].tolist(), [0.0, 0.0])
        self.assertEqual(str(data.index.tz), "UTC")

    def test_epoch_seconds_require_explicit_unit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.csv"
            path.write_text(csv_rows(1).replace("2025-01-01T00:00:00Z", "1735689600"))
            with self.assertRaisesRegex(ValueError, "timestamp_unit"):
                DataLoader(path)
            loader = DataLoader(path, timestamp_unit="s", source_timeframe="M1")
            self.assertEqual(loader.data.index[0].year, 2025)
            self.assertEqual(loader.close_time(loader.data.index[0]).minute, 1)

    def test_rejects_invalid_ohlc_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.csv"
            path.write_text(
                "timestamp,open,high,low,close\n2025-01-01T00:00:00Z,100,99,98,101",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "low <= open/close <= high"):
                DataLoader(path)

