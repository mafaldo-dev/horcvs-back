# billing/exceptions.py

class InsufficientCreditsError(Exception):
    def __init__(self, message: str, locked_until=None):
        super().__init__(message)
        self.locked_until = locked_until
