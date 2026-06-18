class BaseStrategy:
    """
    Base strategy class that custom strategies should inherit from.
    """
    def __init__(self, broker):
        self.broker = broker

    def update(self, current_candle):
        """
        Called on every new candle.
        
        :param current_candle: A pandas Series containing the current candle's data.
        """
        raise NotImplementedError("Strategies must implement the update method.")
