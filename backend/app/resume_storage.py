"""Coordinate General CV writes with incoming encrypted sync on this host."""
from pathlib import Path
from threading import RLock

_locks = {}
_guard = RLock()


def resume_lock(data_dir):
    key = str(Path(data_dir).resolve())
    with _guard:
        return _locks.setdefault(key, RLock())
