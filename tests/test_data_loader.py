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
    def test_resampling_drops_an_incomplete_terminal_bar(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.csv"
            path.write_text(csv_rows(9), encoding="utf-8")

            data = DataLoader(path, "M5").data

        self.assertEqual(len(data), 1)
        self.assertEqual(data.iloc[0]["open"], 100)
        self.assertEqual(data.iloc[0]["close"], 105)

    def test_volume_is_optional_and_timestamps_are_utc(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.csv"
            path.write_text(csv_rows(2, include_volume=False), encoding="utf-8")

            data = DataLoader(path).data

        self.assertEqual(data["volume"].tolist(), [0.0, 0.0])
        self.assertEqual(str(data.index.tz), "UTC")

    def test_rejects_invalid_ohlc_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candles.csv"
            path.write_text(
                "timestamp,open,high,low,close\n2025-01-01T00:00:00Z,100,99,98,101",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "low <= open/close <= high"):
                DataLoader(path)

