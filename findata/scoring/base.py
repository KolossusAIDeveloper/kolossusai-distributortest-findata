"""Base class for all scoring modules."""

from abc import ABC, abstractmethod
from typing import Optional, Tuple


class BaseScoringModule(ABC):
    """
    Every module returns a (score, detail) tuple.
    score: float in [-1, +1] or None if data is insufficient.
    detail: dict with supporting data for the analyst UI and audit log.
    """

    @abstractmethod
    def score(self, symbol: str, data: dict) -> Tuple[Optional[float], dict]:
        ...

    @staticmethod
    def clamp(val: float, lo: float = -1.0, hi: float = 1.0) -> float:
        return max(lo, min(hi, val))
