import pandas as pd
from pathlib import Path

# Create a small dataset of M1 candles
dates = pd.date_range('2025-01-01 00:00:00', periods=10, freq='1min')
data = {
    'timestamp': dates,
    'open': [100, 101, 102, 103, 104, 105, 106, 107, 108, 109],
    'high': [102, 103, 104, 105, 106, 107, 108, 109, 110, 111],
    'low': [99, 100, 101, 102, 103, 104, 105, 106, 107, 108],
    'close': [101, 102, 103, 104, 105, 106, 107, 108, 109, 110],
    'volume': [1000] * 10
}

df = pd.DataFrame(data)
output_path = Path("dat/test_data.csv")
output_path.parent.mkdir(parents=True, exist_ok=True)
df.to_csv(output_path, index=False)
print(f"Created {output_path}")
