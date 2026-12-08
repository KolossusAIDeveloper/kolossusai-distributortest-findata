"""Storage interface — swap file backend for DB without touching business logic."""
from .file_store import FileStore

__all__ = ["FileStore"]
