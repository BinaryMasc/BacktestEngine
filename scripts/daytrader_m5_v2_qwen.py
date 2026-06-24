from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    """Daytrader M5 v2 - scalping with ring buffer for performance"""
    def __init__(self, broker):
        super().__init__(broker)
        # Use fixed-size ring buffer for performance
        self.buf_size = 50
        self.closes = []
        self.highs = []
        self.lows = []
        self.opens = []
        self.bar_count = 0
        self.entry_bar = 0
        self.sl_pct = 0.005
        
        self.adx_period = 14
        self.rsi_period = 14
        self.atr_period = 14
        self.adx_threshold = 20
        self.rsi_low = 35
        self.rsi_high = 65
        self.lookback = 20
        self.zone_pct = 0.006  # 0.6% zone (100min range)
        self.atr_sl_mult = 1.5
        self.sl_min = 0.003    # 0.30%
        self.sl_max = 0.015    # 1.50%
        self.tp_pct = 0.004    # 0.40% TP
        self.max_bars = 24     # 2 hours max
        
    def calc_rsi(self):
        n = len(self.closes)
        if n < self.rsi_period + 1:
            return 50.0
        gains = 0.0
        losses = 0.0
        start = n - self.rsi_period
        for i in range(start, n):
            d = self.closes[i] - self.closes[i-1]
            if d > 0:
                gains += d
            else:
                losses -= d
        avg_gain = gains / self.rsi_period
        avg_loss = losses / self.rsi_period
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))
    
    def calc_atr(self):
        n = len(self.highs)
        if n < self.atr_period + 1:
            return 0.0
        total = 0.0
        for i in range(n - self.atr_period, n):
            h = self.highs[i]
            l = self.lows[i]
            pc = self.closes[i-1]
            tr = max(h - l, abs(h - pc), abs(l - pc))
            total += tr
        return total / self.atr_period
    
    def calc_adx_di(self):
        n = len(self.highs)
        p = self.adx_period
        if n < p * 2 + 1:
            return 0.0, 0.0, 0.0
        
        plus_dm_sum = 0.0
        minus_dm_sum = 0.0
        tr_sum = 0.0
        
        for i in range(n - p, n):
            h = self.highs[i]
            l = self.lows[i]
            ph = self.highs[i-1]
            pl = self.lows[i-1]
            pc = self.closes[i-1]
            
            up = h - ph
            dn = pl - l
            plus_dm_sum += up if (up > dn and up > 0) else 0.0
            minus_dm_sum += dn if (dn > up and dn > 0) else 0.0
            tr_sum += max(h - l, abs(h - pc), abs(l - pc))
        
        if tr_sum == 0:
            return 0.0, 0.0, 0.0
        
        atr = tr_sum / p
        plus_di = 100.0 * (plus_dm_sum / p) / atr
        minus_di = 100.0 * (minus_dm_sum / p) / atr
        
        di_sum = plus_di + minus_di
        if di_sum == 0:
            return 0.0, plus_di, minus_di
        dx = abs(plus_di - minus_di) / di_sum * 100.0
        return dx, plus_di, minus_di
    
    def update(self, current_candle):
        # Ring buffer: keep only last buf_size candles
        self.highs.append(float(current_candle['high']))
        self.lows.append(float(current_candle['low']))
        self.closes.append(float(current_candle['close']))
        self.opens.append(float(current_candle['open']))
        self.bar_count += 1
        
        # Trim buffer
        if len(self.closes) > self.buf_size:
            self.closes = self.closes[-self.buf_size:]
            self.highs = self.highs[-self.buf_size:]
            self.lows = self.lows[-self.buf_size:]
            self.opens = self.opens[-self.buf_size:]
        
        price = self.closes[-1]
        
        if self.bar_count < 35:
            return
        
        # --- EXIT LOGIC ---
        if self.broker.has_open_position() and self.broker.position:
            bars_held = self.bar_count - self.entry_bar
            if bars_held >= self.max_bars:
                self.broker.close_position()
                return
            
            entry = self.broker.position.entry_price
            side = self.broker.position.side
            
            if side == 'long':
                if price <= entry * (1.0 - self.sl_pct):
                    self.broker.close_position()
                    return
                if price >= entry * (1.0 + self.tp_pct):
                    self.broker.close_position()
                    return
            else:
                if price >= entry * (1.0 + self.sl_pct):
                    self.broker.close_position()
                    return
                if price <= entry * (1.0 - self.tp_pct):
                    self.broker.close_position()
                    return
            return
        
        # --- ENTRY LOGIC ---
        adx, plus_di, minus_di = self.calc_adx_di()
        rsi = self.calc_rsi()
        atr = self.calc_atr()
        
        if atr == 0 or adx < self.adx_threshold:
            return
        
        if plus_di == minus_di:
            return
        
        self.sl_pct = min(max(atr * self.atr_sl_mult / price, self.sl_min), self.sl_max)
        
        lb = min(self.lookback, len(self.highs) - 1)
        recent_high = max(self.highs[-lb:])
        recent_low = min(self.lows[-lb:])
        zone_range = (recent_high - recent_low) / recent_low
        
        if zone_range > self.zone_pct:
            return
        
        if not (self.rsi_low < rsi < self.rsi_high):
            return
        
        if plus_di > minus_di and price >= recent_high * 0.9995:
            self.entry_bar = self.bar_count
            self.broker.buy(size=1.0)
        
        elif minus_di > plus_di and price <= recent_low * 1.0005:
            self.entry_bar = self.bar_count
            self.broker.sell(size=1.0)
