from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

_seed_force: ContextVar[bool] = ContextVar('cms_seed_force', default=False)


def seed_force_enabled() -> bool:
    return _seed_force.get()


@contextmanager
def seed_force_context(force: bool):
    token = _seed_force.set(force)
    try:
        yield
    finally:
        _seed_force.reset(token)
