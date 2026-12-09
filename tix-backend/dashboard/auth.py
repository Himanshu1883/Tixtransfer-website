from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect
from django.http import HttpResponseForbidden

from api.models import User
from dashboard.permissions import SUPPORT_URL_NAMES, marketing_may_access

SESSION_USER_KEY = 'dashboard_user_id'


def get_dashboard_user(request):
    user_id = request.session.get(SESSION_USER_KEY)
    if not user_id:
        return None
    return User.objects.filter(
        pk=user_id,
        is_active=True,
        role__in=User.BACKEND_ROLES,
    ).first()


def login_user(request, user: User) -> None:
    request.session[SESSION_USER_KEY] = user.pk
    request.session.cycle_key()


def logout_user(request) -> None:
    request.session.pop(SESSION_USER_KEY, None)
    request.session.cycle_key()


def admin_required(view_func):
    """Backend login required, with explicit role restrictions on every route."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user = get_dashboard_user(request)
        if user is None:
            return redirect('dashboard:login')
        request.dashboard_user = user
        url_name = getattr(request.resolver_match, 'url_name', None)
        if user.role == User.ROLE_SUPPORT and (url_name not in SUPPORT_URL_NAMES or request.method not in ('GET', 'HEAD')):
            return HttpResponseForbidden('Customer Support can view the dashboard, orders and customers only.')
        if user.role == User.ROLE_MARKETING and not marketing_may_access(url_name):
            messages.error(request, 'You do not have permission to access that area.')
            return redirect('dashboard:home')
        return view_func(request, *args, **kwargs)

    return wrapper


def orders_access_required(view_func):
    """Admins manage orders; Customer Support has read-only order/customer access."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user = get_dashboard_user(request)
        if user is None:
            return redirect('dashboard:login')
        request.dashboard_user = user
        if user.role not in (User.ROLE_ADMIN, User.ROLE_SUPPORT):
            messages.error(request, 'You do not have permission to access that area.')
            return redirect('dashboard:home')
        if user.role == User.ROLE_SUPPORT and request.method not in ('GET', 'HEAD'):
            return HttpResponseForbidden('Order changes require an administrator.')
        return view_func(request, *args, **kwargs)
    return wrapper


def admin_only_required(view_func):
    """Admin role only — storefront users, backend users, API key."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user = get_dashboard_user(request)
        if user is None:
            return redirect('dashboard:login')
        request.dashboard_user = user
        if user.role != User.ROLE_ADMIN:
            messages.error(request, 'Admin access is required for that area.')
            return redirect('dashboard:home')
        return view_func(request, *args, **kwargs)

    return wrapper
