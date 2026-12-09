"""Keep editorial page generation out of supplier imports."""
from contextlib import contextmanager
from contextvars import ContextVar

_active = ContextVar('catalog_import_active', default=False)


def catalog_import_active():
    return _active.get()


@contextmanager
def catalog_import():
    token = _active.set(True)
    try:
        yield
    finally:
        _active.reset(token)
