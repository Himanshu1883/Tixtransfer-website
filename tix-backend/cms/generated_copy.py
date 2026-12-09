"""Generated section text (team and tournament pages) is off when pages are served.

The admin's saved heading, kicker, text and buttons are what the site shows; a blank field shows
nothing. The generators that used to fill blank fields ("Upcoming Arsenal matches", "Browse Other
Teams"…) only run inside ``fill_generated_copy()``, which the one-time
``backfill_entity_section_copy`` command uses to save that text into the empty admin fields.
"""
from contextlib import contextmanager
from contextvars import ContextVar

_FILLING = ContextVar('cms_fill_generated_copy', default=False)

# Text fields the generators used to fill (a hub background image is design, not text, and still applies).
COPY_FIELDS = ('heading', 'subheading', 'body', 'cta_label', 'cta_href')


def filling_generated_copy() -> bool:
    return _FILLING.get()


@contextmanager
def fill_generated_copy():
    token = _FILLING.set(True)
    try:
        yield
    finally:
        _FILLING.reset(token)
