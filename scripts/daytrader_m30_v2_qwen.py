from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    """Daytrader M30 v2 - optimized zone/ADX/DI parameters"""
    def __init__(self, broker):
        super().__init__(broker)
        self.closes = []
        self.highs = []
        self.lows = []
        self.opens = []
        self.bar_count = 0
        self.entry_bar = 0
        self.sl_pct = 0.01
        
        # Tuned params based on ADX dial research
        self.adx_period = 14
        self.rsi_period = 14
        self.atr_period = 14
        self.adx_threshold = 20  # Key dial: 20 = more trades, ~65% WR
        self.rsi_low = 35
        self.rsi_high = 65
        self.lookback = 20
        self.zone_pct = 0.015  # 1.5% zone (10hr range for BTC ~$1500)
        self.atr_sl_mult = 2.0
        self.sl_min = 0.005    # 0.50%
        self.sl_max = 0.03     # 3.00%
        self.tp_pct = 0.008    # 0.80% TP
        self.max_bars = 16     # 8 hours max
        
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
        self.highs.append(float(current_candle['high']))
        self.lows.append(float(current_candle['low']))
        self.closes.append(float(current_candle['close']))
        self.opens.append(float(current_candle['open']))
        self.bar_count += 1
        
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
        
        # DI filter is #1 WR predictor
        if plus_di <= minus_di and minus_di <= plus_di:
            return  # No clear direction
        
        # Dynamic SL
        self.sl_pct = min(max(atr * self.atr_sl_mult / price, self.sl_min), self.sl_max)
        
        # Consolidation zone
        lb = min(self.lookback, self.bar_count - 1)
        recent_high = max(self.highs[-lb:])
        recent_low = min(self.lows[-lb:])
        zone_range = (recent_high - recent_low) / recent_low
        
        if zone_range > self.zone_pct:
            return
        
        # RSI filter
        if not (self.rsi_low < rsi < self.rsi_high):
            return
        
        # Long: DI+ > DI- and price near range high
        if plus_di > minus_di and price >= recent_high * 0.998:
            self.entry_bar = self.bar_count
            self.broker.buy(size=1.0)
        
        # Short: DI- > DI+ and price near range low
        elif minus_di > plus_di and price <= recent_low * 1.002:
            self.entry_bar = self.bar_count
            self.broker.sell(size=1.0)
