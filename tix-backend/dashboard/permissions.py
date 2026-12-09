"""Dashboard route access by backend role."""

from __future__ import annotations

# Marketing staff: catalog data + Pages & UI (all CMS routes). No Settings.
ADMIN_ONLY_URL_NAMES = frozenset(
    {
        'league-standings',
        'audit-logs',
        'audit-log-detail',
        'customers',
        'customer-detail',
        'users',
        'user-edit',
        'user-delete',
        'backend-users',
        'backend-user-add',
        'backend-user-edit',
        'backend-user-delete',
        'settings-api-key',
    }
)


def marketing_may_access(url_name: str | None) -> bool:
    if not url_name:
        return True
    return url_name not in ADMIN_ONLY_URL_NAMES


SUPPORT_URL_NAMES = frozenset({'home', 'orders', 'order-detail', 'customers', 'customer-detail'})
