import pandas as pd
import numpy as np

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
df.to_csv('dat/test_data.csv', index=False)
print("Created dat/test_data.csv")
