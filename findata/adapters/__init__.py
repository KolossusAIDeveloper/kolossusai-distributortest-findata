"""Data adapters — swappable behind a common interface."""
from .base import BaseAdapter
from .mock_adapter import MockAdapter

__all__ = ["BaseAdapter", "MockAdapter"]
