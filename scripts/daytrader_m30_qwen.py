from strategies.base import BaseStrategy
import pandas as pd

class Strategy(BaseStrategy):
    def __init__(self, broker):
        super().__init__(broker)
        self.candles = []
        
        # M30 params - balanced frequency
        self.adx_period = 14
        self.rsi_period = 14
        self.atr_period = 14
        self.adx_threshold = 21  # Trend strength (from memory - key dial)
        self.rsi_low = 38
        self.rsi_high = 58
        self.zone_pct = 0.005  # 0.5% consolidation zone
        self.atr_sl_mult = 2.0
        self.sl_min = 0.005  # 0.50% min stop
        self.sl_max = 0.03   # 3.00% max stop
        self.tp_pct = 0.006  # 0.60% take profit
        self.max_bars = 12   # 6 hours max hold (12 x 30min)
        
    def calc_rsi(self, closes, period=14):
        if len(closes) < period + 1:
            return 50
        deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
        gains = [d if d > 0 else 0 for d in deltas[-period:]]
        losses = [-d if d < 0 else 0 for d in deltas[-period:]]
        avg_gain = sum(gains) / period
        avg_loss = sum(losses) / period
        if avg_loss == 0:
            return 100
        rs = avg_gain / avg_loss
        return 100 - (100 / (1 + rs))
    
    def calc_atr(self, candles, period=14):
        if len(candles) < period:
            return 0
        trs = []
        for i in range(-period, 0):
            h = candles[i]['high']
            l = candles[i]['low']
            prev_c = candles[i-1]['close'] if i > -len(candles) else candles[i]['open']
            tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
            trs.append(tr)
        return sum(trs) / len(trs)
    
    def calc_adx(self, candles, period=14):
        if len(candles) < period * 2:
            return 0, 0, 0
        plus_dm = []
        minus_dm = []
        trs = []
        
        for i in range(-period*2, 0):
            h = candles[i]['high']
            l = candles[i]['low']
            prev_h = candles[i-1]['high']
            prev_l = candles[i-1]['low']
            prev_c = candles[i-1]['close']
            
            up_move = h - prev_h
            down_move = prev_l - l
            
            plus_dm.append(up_move if up_move > down_move and up_move > 0 else 0)
            minus_dm.append(down_move if down_move > up_move and down_move > 0 else 0)
            tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
            trs.append(tr)
        
        atr = sum(trs[-period:]) / period
        plus_di = 100 * (sum(plus_dm[-period:]) / period) / atr if atr > 0 else 0
        minus_di = 100 * (sum(minus_dm[-period:]) / period) / atr if atr > 0 else 0
        
        dx = abs(plus_di - minus_di) / (plus_di + minus_di) * 100 if (plus_di + minus_di) > 0 else 0
        return dx, plus_di, minus_di
    
    def update(self, current_candle):
        self.candles.append({
            'high': current_candle['high'],
            'low': current_candle['low'],
            'close': current_candle['close'],
            'open': current_candle['open'],
            'volume': current_candle['volume']
        })
        
        if len(self.candles) < 30:
            return
        
        closes = [c['close'] for c in self.candles]
        price = current_candle['close']
        
        # Check time-based exit
        if self.broker.has_open_position() and self.broker.position:
            bars_held = len(self.candles) - self.entry_bar
            if bars_held >= self.max_bars:
                self.broker.close_position()
                return
            
            # Check SL/TP
            entry = self.broker.position.entry_price
            side = self.broker.position.side
            
            if side == 'long':
                if price <= entry * (1 - self.sl_pct):
                    self.broker.close_position()
                    return
                if price >= entry * (1 + self.tp_pct):
                    self.broker.close_position()
                    return
            else:  # short
                if price >= entry * (1 + self.sl_pct):
                    self.broker.close_position()
                    return
                if price <= entry * (1 - self.tp_pct):
                    self.broker.close_position()
                    return
        
        if self.broker.has_open_position():
            return
        
        # Calculate indicators
        adx, plus_di, minus_di = self.calc_adx(self.candles, self.adx_period)
        rsi = self.calc_rsi(closes, self.rsi_period)
        atr = self.calc_atr(self.candles, self.atr_period)
        
        # Trend filter - DI filter is #1 WR predictor
        if adx < self.adx_threshold:
            return
        
        # Calculate stop distance
        self.sl_pct = min(max(atr * self.atr_sl_mult / price, self.sl_min), self.sl_max)
        
        # Consolidation zone check
        recent_high = max([c['high'] for c in self.candles[-20:]])
        recent_low = min([c['low'] for c in self.candles[-20:]])
        zone_range = (recent_high - recent_low) / recent_low
        
        if zone_range > self.zone_pct:
            return
        
        # Long entry - DI filter critical
        if plus_di > minus_di and self.rsi_low < rsi < self.rsi_high:
            if price > recent_high * 0.998:  # Near breakout
                self.entry_bar = len(self.candles)
                self.broker.buy(size=1.0)
        
        # Short entry
        elif minus_di > plus_di and self.rsi_low < rsi < self.rsi_high:
            if price < recent_low * 1.002:  # Near breakdown
                self.entry_bar = len(self.candles)
                self.broker.sell(size=1.0)
