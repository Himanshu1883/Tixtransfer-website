"""SEO task 17: test strings and placeholder text never reach a published title or description.

Live had "Music & Show Tickets 123" as a page title. Saving a page whose title, SEO title or SEO
description holds such text is rejected (SitePage.clean, used by the admin and dashboard forms)."""
from __future__ import annotations

import re

# Whole-word markers only, so real titles ("Top 100 Seats", "Test match tickets") still pass.
PLACEHOLDER = re.compile(
    r'(?:^|\s)(?:123|1234|asdf|qwerty|lorem ipsum|dolor sit amet|placeholder text|test test|testing 123|dummy (?:text|title))(?=\s|$|[|,.:;!?-])',
    re.IGNORECASE,
)


def placeholder_in(value: str | None) -> str:
    """The placeholder found in `value`, or ''."""
    match = PLACEHOLDER.search(value or '')
    return match.group(0).strip() if match else ''


def placeholder_errors(fields: dict[str, str | None]) -> dict[str, str]:
    """{field: message} for every field holding placeholder text."""
    errors = {}
    for name, value in fields.items():
        found = placeholder_in(value)
        if found:
            errors[name] = f'Remove the placeholder text "{found}" before saving; it would be published as is.'
    return errors


_CATALOG_IDENTIFIER = re.compile(r"[0-9a-f]{32}", re.IGNORECASE)

def public_catalog_title(value: str | None) -> bool:
    """Supplier identifiers and known test copy are not public competition names."""
    title = (value or '').strip()
    return bool(title and not _CATALOG_IDENTIFIER.fullmatch(title)
                and title.casefold() != 'abc' and not placeholder_in(title))
