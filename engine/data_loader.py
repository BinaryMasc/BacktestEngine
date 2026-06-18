import pandas as pd

class DataLoader:
    def __init__(self, data_path, timeframe):
        self.data_path = data_path
        self.timeframe = timeframe
        self.data = self._load_and_resample()

    def _load_and_resample(self):
        print(f"Loading data from {self.data_path}...")
        df = pd.read_csv(self.data_path, low_memory=False)
        
        # Standardize column names
        df.columns = [col.lower().strip() for col in df.columns]
        
        # Ensure timestamp column exists
        if 'timestamp' in df.columns:
            time_col = 'timestamp'
        elif 'date' in df.columns:
            time_col = 'date'
        elif 'time' in df.columns:
            time_col = 'time'
        elif 'datetime' in df.columns:
            time_col = 'datetime'
        else:
            raise ValueError("Could not find a timestamp, date, time, or datetime column in CSV.")
            
        # Parse dates and set as index
        df[time_col] = pd.to_datetime(df[time_col])
        df.set_index(time_col, inplace=True)
        df.sort_index(inplace=True)
        
        # Keep essential columns
        essential_cols = ['open', 'high', 'low', 'close']
        for col in essential_cols:
            if col not in df.columns:
                raise ValueError(f"Missing required column: {col}")
                
        # Optional columns
        if 'volume' not in df.columns:
            df['volume'] = 0
            
        df = df[essential_cols + ['volume']]
        
        # Resample if timeframe is specified and not None
        if self.timeframe:
            print(f"Resampling data to {self.timeframe}...")
            # Note: Pandas offset aliases are things like '1T', '5T' for minutes, 'H' for hour.
            # Map standard inputs like M1, M5, H1 to pandas aliases
            tf_map = {
                'M1': '1min', 'M5': '5min', 'M15': '15min', 'M30': '30min',
                'H1': '1h', 'H4': '4h',
                'D1': '1D'
            }
            pd_tf = tf_map.get(self.timeframe.upper(), self.timeframe)
            
            resampled = df.resample(pd_tf).agg({
                'open': 'first',
                'high': 'max',
                'low': 'min',
                'close': 'last',
                'volume': 'sum'
            })
            resampled.dropna(inplace=True)
            return resampled
        
        return df

    def get_iterator(self):
        """Yields each candle as a pandas Series."""
        for index, row in self.data.iterrows():
            yield row
