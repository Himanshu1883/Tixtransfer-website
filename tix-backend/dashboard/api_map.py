"""Read-only inventory of registered API routes; never calls the endpoints."""
import inspect
import re
from django.conf import settings
from django.urls import URLResolver, get_resolver

GROUPS = ('CMS content', 'Customer account', 'Authentication', 'Catalogue & search',
          'Checkout & orders', 'Payments & webhooks', 'Forms & subscriptions', 'System')

CONTRACTS = {
    'cms-media-asset': ('Image title, localized alt text and caption, decorative state, public rights owner and rights notice, dimensions, delivery variants and ImageObject metadata.', 'Path: pk (media UUID); query: lang (en/ar). Blank Arabic fields fall back to English.'),
    'cms-page-media': ('Media metadata and credits for images referenced by a published storefront page. Unpublished or unknown pages return an empty list.', 'GET: path (storefront path, e.g. /en/about), lang (en/ar)'),
    'cms-report-not-found': ('Record an observed storefront not-found page in the 404 URLs dashboard. Repeated requests aggregate by URL; sensitive query values are excluded.', 'POST JSON: path (same-site path, max 2048), referrer (optional). Rate limit: 120 reports per minute per source IP.'),
    'cms-tournament-detail': ('Tournament catalogue events and live starting-price tables. First 20 events, then 20 per Show more (editable in the section Data tab); follow data.events_pagination.next_events for the compact response.', 'Path: slug; query: lang, events_page, events_per_page (1–100), events_section, events_only=1, search, date_from, date_to'),
    'cms-football-tournament-detail': ('Alias of the tournament CMS endpoint, including catalogue event pagination.', 'Path: slug; query: lang, events_page, events_per_page (1–100), events_section'),
    'auth-signup': ('Request a signup verification code.', 'POST: email, name/full_name, password, confirm_password'),
    'auth-signup-verify': ('Verify signup and create a customer session.', 'POST: email, otp'),
    'auth-login': ('Sign in and receive access/refresh tokens.', 'POST: email, password'),
    'auth-refresh': ('Rotate the refresh token and issue an access token.', 'POST: refresh'),
    'auth-logout': ('Revoke the supplied refresh token.', 'POST: refresh'),
    'auth-me': ('Read the signed-in customer.', 'Bearer access token'),
    'auth-forgot-password': ('Request a password-reset code.', 'POST: email'),
    'auth-reset-password': ('Verify the reset code and change password.', 'POST: email, otp, password, confirm_password'),
    'cart-create': ('Create a checkout for a ticket listing.', 'POST: event_id, ticket_id, quantity; optional locale. Send customer Bearer token when signed in.'),
    'cart-detail': ('Read or release a checkout cart.', 'Path: cart_id; X-Cart-Token or owning customer token'),
    'cart-details': ('Save customer contact details and reserve tickets.', 'POST: first_name, last_name, email, dialing_code, mobile, newsletter, terms_accepted'),
    'cart-attendees': ('Save ticket attendee information.', 'POST: attendees; use the attendee-fields endpoint for required fields'),
    'cart-attendee-fields': ('Read attendee requirements for this event.', 'Path: cart_id'),
    'cart-payment-intent': ('Start checkout payment using server-calculated amounts.', 'POST; returns Stripe client_secret and publishable_key'),
    'cart-booking': ('Read order confirmation and refresh payment state.', 'Path: cart_id'),
    'cart-recover': ('Recover an abandoned checkout using the emailed token.', 'POST: token'),
    'stripe-webhook': ('Receive Stripe payment notifications. Provider endpoint, not a storefront request.', 'POST: raw Stripe event; Stripe-Signature header'),
    'seatsbrokers-webhook': ('Receive supplier booking and ticket-delivery notifications.', 'POST: supplier payload; configured secret and kind in path'),
    'ticket-file': ('Read a delivered ticket using its signed download token.', 'Path: token; returns a file, not JSON'),
    'cms-account-profile': ('Read or update the signed-in customer profile.', 'PATCH: first_name, last_name, mobile, dialing_code, newsletter; email is read-only'),
    'cms-account-orders': ('List the current customer’s orders.', 'GET: status, q, date_from, date_to, page, per_page (1–50)'),
    'cms-account-order': ('Read an owned order and ticket delivery details.', 'Path: booking_no'),
    'cms-account-password': ('Change the customer password and rotate refresh sessions.', 'POST: current_password, password, confirm_password'),
    'cms-account-verify-email': ('Verify account email and recover eligible guest orders.', 'POST {} to send code; POST {otp} to verify'),
    'cms-account-card-setup': ('Create a Stripe SetupIntent to save a card securely.', 'POST: currency; confirm using Stripe.js, never send card numbers to this API'),
    'cms-account-card-detail': ('Set a saved card as default or remove it.', 'PATCH: currency; DELETE query: currency; path: method_id'),
    'cms-account-payment-methods': ('List the customer’s saved cards.', 'GET: currency, starting_after'),
    'cms-my-account': ('Account CMS copy, private profile, order counts and available actions.', 'Customer Bearer token'),
    'cms-events': ('All-events CMS page and filtered upcoming events.', 'GET: category, city, team, date_from, date_to, page, per_page'),
    'newsletter-subscribe': ('Subscribe an email to the storefront newsletter.', 'POST: email'),
    'request-ticket-submit': ('Submit a customer ticket request.', 'POST: ticket-request form fields'),
    'catalog-search': ('Search catalogue entities and events.', 'GET: q and supported search filters'),
    'site-search': ('Root-path alias for catalogue search.', 'GET: q'),
    'health': ('Application health check.', 'GET; no customer session required'),
}


# Event-list pagination is shared by public CMS pages, including generic page routes.
for _route in (
    'cms-homepage', 'cms-football-tickets', 'cms-music-show-tickets', 'cms-sports-tickets',
    'cms-more-tickets', 'cms-team-detail', 'cms-football-team-detail', 'cms-artist-detail',
    'cms-performer-detail', 'cms-venue-detail', 'cms-city-detail', 'cms-country-detail',
    'cms-event-detail', 'cms-page-detail', 'cms-sports-category-detail', 'cms-events',
    'cms-venue-seating-plan', 'MusicShowCategoriesView',
):
    CONTRACTS[_route] = (
        'Published CMS page with paginated event sections. Follow each section pagination.next_events for Show more. Initial and additional counts are editable in the section Data tab.',
        'Query: lang, events_page, events_per_page (additional batch, 1–100), events_section, events_only=1, tab, search, date_from, date_to',
    )


def registered_routes(patterns=None, prefix=''):
    for entry in (get_resolver().url_patterns if patterns is None else patterns):
        path = prefix + str(entry.pattern)
        if isinstance(entry, URLResolver):
            # Skip admin/media URLs; this catalogue documents HTTP APIs only.
            if not prefix and not (path.startswith('api/') or path == ''):
                continue
            yield from registered_routes(entry.url_patterns, path)
        elif path.startswith('api/') or path == 'search/':
            if '(?P<format>' in path:
                continue  # DRF content-negotiation aliases use the same methods/contracts.
            path = re.sub(r'\(\?P<(\w+)>[^)]+\)', lambda match: '<' + match.group(1) + '>', path)
            path = path.replace('^', '').replace('$', '').replace(r'\Z', '')
            yield '/' + path, entry


def _group(path):
    if '/webhooks/' in path or '/payment-intent/' in path:
        return 'Payments & webhooks'
    if path.startswith('/api/cms/my-account/'):
        return 'Customer account'
    if path.startswith('/api/cms/'):
        return 'CMS content'
    if path.startswith('/api/auth/'):
        return 'Authentication'
    if path.startswith(('/api/cart/', '/api/tickets/')):
        return 'Checkout & orders'
    if path.startswith(('/api/subscribe/', '/api/request-ticket/')):
        return 'Forms & subscriptions'
    if path in ('/api/', '/api/health/'):
        return 'System'
    return 'Catalogue & search'


def api_rows(editor_rows):
    def normalized(path):
        return re.sub(r'<[^:>]+:([^>]+)>', lambda match: '<' + match.group(1) + '>', path)
    editors = {normalized(row['api']): row for row in editor_rows}
    rows = []
    for path, entry in registered_routes():
        callback = entry.callback
        cls = getattr(callback, 'cls', None) or getattr(callback, 'view_class', None)
        actions = getattr(callback, 'actions', None)
        if actions:
            methods = [m.upper() for m in actions if m not in ('head', 'options')]
        elif cls:
            methods = [m.upper() for m in cls.http_method_names if m not in ('head', 'options') and hasattr(cls, m)]
        else:
            methods = ['POST'] if entry.name in ('stripe-webhook', 'seatsbrokers-webhook') else ['GET']
        name = entry.name or (cls.__name__ if cls else callback.__name__)
        description, parameters = CONTRACTS.get(name, ('', ''))
        if not description:
            description = (inspect.getdoc(cls or callback) or '').split('\n\n')[0].replace('\n', ' ')[:450]
            if not description or description.startswith(('The base class', 'Base class')):
                description = ('Read published CMS content for ' if path.startswith('/api/cms/') else 'Access ') + name.replace('-', ' ') + '.'
        if not parameters:
            path_params = re.findall(r'<([^>]+)>', path)
            parameters = ('Path: ' + ', '.join(path_params) + '. ') if path_params else ''
            filters = getattr(cls, 'filterset_class', None)
            if filters:
                parameters += 'Filters: ' + ', '.join(filters.base_filters) + '. '
            if path.startswith('/api/cms/'):
                parameters += 'GET: lang for localized content where supported.'
            elif actions and 'list' in actions.values():
                parameters += 'Paginated collection; see response meta and links.'
        protected = path.startswith(getattr(settings, 'API_KEY_PROTECTED_PREFIX', '/api/')) and not any(
            path.startswith(p) for p in settings.API_KEY_EXEMPT_PATH_PREFIXES)
        auth = ['x-api-key (when enforcement is enabled)'] if protected else []
        if path.startswith('/api/cms/my-account/') or name == 'auth-me':
            auth.append('Customer Bearer access token')
        elif name == 'cart-recover':
            auth.append('Emailed recovery token')
        elif name == 'cart-create':
            auth.append('Optional customer Bearer token')
        elif path.startswith('/api/cart/'):
            auth.append('Cart token or owning customer for existing carts; send Bearer token when signed in')
        elif name == 'stripe-webhook':
            auth.append('Stripe-Signature verification')
        elif name == 'seatsbrokers-webhook':
            auth.append('Configured supplier secret')
        elif name == 'ticket-file':
            auth.append('Signed ticket token')
        editor = editors.get(normalized(path), {})
        if path.startswith('/api/cms/my-account/'):
            editor = editors.get('/api/cms/my-account/', editor)
        rows.append({'api': path, 'name': name.replace('-', ' ').replace('_', ' ').title(),
                     'method': ' / '.join(methods), 'group': _group(path),
                     'description': description, 'parameters': parameters,
                     'authentication': ' + '.join(auth) or 'No API key or customer session required',
                     'editor_url': editor.get('editor_url', ''),
                     'editor_label': editor.get('editor_label', 'Managed by application logic')})
    return sorted(rows, key=lambda row: (GROUPS.index(row['group']), row['api']))
