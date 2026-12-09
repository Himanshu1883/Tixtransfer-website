from django.conf import settings
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.shortcuts import redirect, render
from django.urls import reverse

from cms.models import SiteConfiguration
from dashboard.auth import admin_only_required
from dashboard.views import _base_context

@admin_only_required
@require_POST
def reset_storefront_cache(request):
    from cms.public_cache import reset_storefront_cache as reset_cache
    if reset_cache():
        from storefront.jobs import request_rebuild
        from storefront.invalidation import enqueue_invalidation
        from django.db import transaction
        with transaction.atomic():
            request_rebuild()
            for tag in ('snapshot:home', 'snapshot:layout', 'discovery'):
                enqueue_invalidation(tag)
        return JsonResponse({'message': 'Storefront cache refresh queued.'})
    return JsonResponse({'message': 'Could not clear the storefront cache. Please retry.'}, status=503)


@admin_only_required
def api_key_settings(request):
    config = SiteConfiguration.load()
    current_api_key = (config.api_key or '').strip()
    has_db_key = bool(current_api_key)
    env_key = (getattr(settings, 'API_KEY', '') or '').strip()

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action in ('generate', 'rotate'):
            if action == 'rotate' and not request.POST.get('confirm'):
                messages.error(request, 'Check the confirmation box to rotate the API key.')
                return redirect('dashboard:settings-api-key')
            had_db_key = has_db_key
            SiteConfiguration.rotate_api_key()
            verb = 'Generated' if action == 'generate' and not had_db_key else 'Rotated'
            messages.success(request, f'{verb} and saved to the database.')
            return redirect(f'{reverse("dashboard:settings-api-key")}?saved=1')
        messages.error(request, 'Unknown action.')
        return redirect('dashboard:settings-api-key')

    config.refresh_from_db()
    current_api_key = (config.api_key or '').strip()
    return render(
        request,
        'dashboard/settings/api_key.html',
        _base_context(
            request,
            title='API key',
            active='settings-api-key',
            config=config,
            current_api_key=current_api_key,
            has_db_key=bool(current_api_key),
            using_env_fallback=not current_api_key and bool(env_key),
            env_fallback_configured=bool(env_key),
            show_saved_badge=request.GET.get('saved') == '1',
        ),
    )


CURRENCY_FIELDS = ('name', 'symbol', 'rate', 'markup_percent', 'auto_update', 'is_enabled', 'is_default', 'sort_order')


def _currency_formset(data=None):
    from django.forms import modelformset_factory
    from api.models import Currency

    formset_class = modelformset_factory(Currency, fields=CURRENCY_FIELDS, extra=0)
    formset = formset_class(data, queryset=Currency.objects.all(), prefix='currencies')
    for form in formset:
        for name in ('name', 'symbol', 'rate', 'markup_percent', 'sort_order'):
            form.fields[name].widget.attrs.setdefault('class', 'input')
        form.fields['rate'].widget.attrs.update({'step': '0.000001', 'min': '0'})
        form.fields['markup_percent'].widget.attrs.update({'step': '0.01', 'min': '0', 'max': '50'})
        if form.instance.code == form.instance.BASE:
            form.fields['rate'].disabled = True  # 1 by definition
    return formset


@admin_only_required
def currency_settings(request):
    """Storefront currencies and exchange rates (api.models.Currency, api/services/currency.py)."""
    from django.db import transaction
    from django.utils import timezone
    from api.models import Currency
    from api.services.currency import RatesUnavailable, clear_public_cache, update_rates

    url = reverse('dashboard:settings-currencies')
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'update-rates':
            try:
                updated = update_rates()
            except RatesUnavailable as exc:
                messages.error(request, f'{exc} Rates were not changed.')
            else:
                messages.success(request, f'Updated live rates for {", ".join(updated) or "no currencies"}.')
            return redirect(url)
        if action == 'add':
            code = (request.POST.get('new_code') or '').strip().upper()
            symbol = (request.POST.get('new_symbol') or '').strip()
            if len(code) != 3 or not code.isalpha() or not symbol:
                messages.error(request, 'Enter a 3-letter currency code and a symbol to add a currency.')
            elif Currency.objects.filter(code=code).exists():
                messages.error(request, f'{code} is already in the list.')
            else:
                Currency.objects.create(code=code, symbol=symbol, name=(request.POST.get('new_name') or '').strip(),
                                        sort_order=Currency.objects.count() + 1)
                clear_public_cache()
                messages.success(request, f'Added {code}. It is offered on the site once it has a rate (update live rates or enter one).')
            return redirect(url)
        formset = _currency_formset(request.POST)
        if formset.is_valid():
            with transaction.atomic():
                for form in formset:
                    if not form.has_changed():
                        continue
                    currency = form.save(commit=False)
                    if 'rate' in form.changed_data:
                        # A typed rate is kept: the daily update no longer overwrites it.
                        currency.auto_update = False
                        currency.rate_source = 'manual'
                        currency.rate_updated_at = timezone.now()
                    currency.save()
                defaults = list(Currency.objects.filter(is_default=True).order_by('sort_order', 'code'))
                keep = defaults[0] if defaults else Currency.objects.get(code=Currency.BASE)
                Currency.objects.exclude(pk=keep.pk).filter(is_default=True).update(is_default=False)
                if not keep.is_default or not keep.is_enabled:
                    Currency.objects.filter(pk=keep.pk).update(is_default=True, is_enabled=True)
            clear_public_cache()
            messages.success(request, 'Currencies saved.')
            return redirect(url)
        messages.error(request, 'Please check the highlighted values.')
    else:
        formset = _currency_formset()

    return render(request, 'dashboard/settings/currencies.html', _base_context(
        request, title='Currencies & exchange rates', active='settings-currencies', formset=formset,
        base=Currency.BASE,
    ))
