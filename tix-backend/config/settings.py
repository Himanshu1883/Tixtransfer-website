"""
Django settings for config project.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

from corsheaders.defaults import default_headers
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / '.env')


def _env_bool(name: str, *, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == '':
        return default
    return raw.strip().lower() in ('1', 'true', 'yes', 'on')


SECRET_KEY = os.environ['SECRET_KEY']
DEBUG = os.environ.get('DEBUG', 'False') == 'True'


def _env_first(*names: str, default: str = '') -> str:
    for name in names:
        value = os.environ.get(name, '').strip()
        if value:
            return value
    return default


STRIPE_SECRET_KEY = _env_first(
    'STRIPE_SECRET_KEY',
    'STRIPE_SECRET',
    'STRIPE_SECRET_GBP',
    'STRIPE_SECRET_EUR',
    default='',
)
STRIPE_WEBHOOK_SECRET = _env_first(
    'STRIPE_WEBHOOK_SECRET',
    'STRIPE_WEBHOOK',
    'STRIPE_WEBHOOK_SECRET_GBP',
    'STRIPE_WEBHOOK_GBP',
    'STRIPE_WEBHOOK_SECRET_EUR',
    'STRIPE_WEBHOOK_EUR',
    default='',
)


def _stripe_account(secret_names: tuple, publishable_names: tuple, webhook_names: tuple) -> dict:
    return {
        'secret_key': _env_first(*secret_names),
        'publishable_key': _env_first(*publishable_names),
        'webhook_secret': _env_first(*webhook_names),
    }


# Checkout payments use the same Stripe accounts as the old storefront: one per checkout currency
# (GBP, EUR, AED) and a default for everything else. A currency without its own keys uses the default.
STRIPE_ACCOUNTS = {
    'default': _stripe_account(
        ('STRIPE_SECRET_KEY', 'STRIPE_SECRET'),
        ('STRIPE_PUBLISHABLE_KEY', 'STRIPE_KEY', 'STRIPE_PUBLIC_KEY'),
        ('STRIPE_WEBHOOK_SECRET', 'STRIPE_WEBHOOK'),
    ),
    # STRIPE_WEBHOOK[_GBP|_EUR|_AED] (no _SECRET) are accepted too — some server .env files use that spelling.
    'gbp': _stripe_account(('STRIPE_SECRET_GBP',), ('STRIPE_KEY_GBP',), ('STRIPE_WEBHOOK_SECRET_GBP', 'STRIPE_WEBHOOK_GBP')),
    'eur': _stripe_account(('STRIPE_SECRET_EUR',), ('STRIPE_KEY_EUR',), ('STRIPE_WEBHOOK_SECRET_EUR', 'STRIPE_WEBHOOK_EUR')),
    # AED events pay into the TixTransfer AED account. Until STRIPE_SECRET_AED is set they keep
    # using the default account (as before).
    'aed': _stripe_account(('STRIPE_SECRET_AED',), ('STRIPE_KEY_AED',), ('STRIPE_WEBHOOK_SECRET_AED', 'STRIPE_WEBHOOK_AED')),
}
# Tags our PaymentIntents (metadata.source). The Stripe accounts are shared with the old storefront,
# so its webhooks see our payments too (and ours see theirs): each side acts only on its own.
STRIPE_PAYMENT_SOURCE = os.environ.get('STRIPE_PAYMENT_SOURCE', '').strip() or 'tixtransfer'

# Refund protection at checkout (shown as XCover): Booking Protect InsuranceHub, as on the old
# storefront. Offered only when both ids are set. BOOKING_PROTECT_ENVIRONMENT=PRODUCTION is live;
# anything else uses InsuranceHub's UAT (test) environment.
BOOKING_PROTECT_VENDOR_ID = os.environ.get('BOOKING_PROTECT_VENDOR_ID', '').strip()
BOOKING_PROTECT_API_KEY = os.environ.get('BOOKING_PROTECT_API_KEY', '').strip()
BOOKING_PROTECT_ENVIRONMENT = os.environ.get('BOOKING_PROTECT_ENVIRONMENT', '').strip() or 'UAT'

# Booking paid orders with SeatsBrokers (order/create → update-attendee). OFF by default: when off a
# paid order stays "paid" and nothing is sent to SeatsBrokers (their order/create makes a real order
# and SeatsBrokers emails about it). Turn on only on purpose, with a listing SeatsBrokers approved.
SEATSBROKERS_BOOKING_ENABLED = _env_bool('SEATSBROKERS_BOOKING_ENABLED', default=False)
# Team inbox for new-booking and failed-booking alerts (defaults to the abandoned-cart alert inbox).
ORDER_ALERT_EMAIL = (
    os.environ.get('ORDER_ALERT_EMAIL', '').strip()
    or os.environ.get('CART_ABANDONMENT_ALERT_EMAIL', '').strip()
)
# Book in a background thread right after the payment is recorded (the retry job is the backstop).
BOOKING_RUN_IN_BACKGROUND = _env_bool('BOOKING_RUN_IN_BACKGROUND', default=True)

# SeatsBrokers webhooks (order status updated, ticket fulfilment) — received at
# /api/webhooks/seatsbrokers/<SEATSBROKERS_WEBHOOK_SECRET>/<kind>/. Unset = webhooks disabled (404).
# SeatsBrokers documents no signature, so the long random secret in the URL is the authentication.
SEATSBROKERS_WEBHOOK_SECRET = os.environ.get('SEATSBROKERS_WEBHOOK_SECRET', '').strip()
# Optional comma-separated sender IPs (once SeatsBrokers publishes them); empty = any IP.
SEATSBROKERS_WEBHOOK_IPS = [
    ip.strip() for ip in os.environ.get('SEATSBROKERS_WEBHOOK_IPS', '').split(',') if ip.strip()
]
# Optional: our partner_id at SeatsBrokers — fulfilment webhooks for any other partner are ignored.
SEATSBROKERS_PARTNER_ID = os.environ.get('SEATSBROKERS_PARTNER_ID', '').strip()
# Partner checkouts (/checkout?token=…): resolves a partner token to the partner's SeatsBrokers
# api_key, which the cart then holds and books with (checkout/partners.py).
# Defaults to <SEATSBROKERS_API_BASE_URL>/api/get-partner-details (same host as the catalog API).
SEATSBROKERS_PARTNER_DETAILS_URL = os.environ.get('SEATSBROKERS_PARTNER_DETAILS_URL', '').strip() or (
    os.environ.get('SEATSBROKERS_API_BASE_URL', 'https://sandbox-externalapi.seatsbrokers.com').strip().rstrip('/')
    + '/api/get-partner-details'
)
# Affiliate links (?token=…&reference=…): which affiliate a token belongs to (attribution only).
SEATSBROKERS_AFFILIATE_DETAILS_URL = os.environ.get('SEATSBROKERS_AFFILIATE_DETAILS_URL', '').strip() or (
    os.environ.get('SEATSBROKERS_API_BASE_URL', 'https://sandbox-externalapi.seatsbrokers.com').strip().rstrip('/')
    + '/api/get-affiliate-details'
)
# Bearer token for both lookups; empty = the catalog connection's token (Admin > Advanced > Config).
SEATSBROKERS_PARTNER_DETAILS_TOKEN = os.environ.get('SEATSBROKERS_PARTNER_DETAILS_TOKEN', '').strip()
# A 1Boxoffice booking's status, totals, partner fee and commission (External-Api get-booking-summary),
# for the read-only copy of partner / affiliate orders in our admin.
SEATSBROKERS_BOOKING_SUMMARY_URL = os.environ.get('SEATSBROKERS_BOOKING_SUMMARY_URL', '').strip() or (
    os.environ.get('SEATSBROKERS_API_BASE_URL', 'https://sandbox-externalapi.seatsbrokers.com').strip().rstrip('/')
    + '/api/get-booking-summary'
)
# Our md5 event / ticket ids → the 1Boxoffice numeric ids (External-Api get-source-ids).
SEATSBROKERS_SOURCE_IDS_URL = os.environ.get('SEATSBROKERS_SOURCE_IDS_URL', '').strip() or (
    os.environ.get('SEATSBROKERS_API_BASE_URL', 'https://sandbox-externalapi.seatsbrokers.com').strip().rstrip('/')
    + '/api/get-source-ids'
)
# Partner / affiliate checkouts on the 1Boxoffice storefront API (Listmyticket-Seller-Api), as the
# old storefront did, so the partner fee and commission are worked out there (checkout/onebox.py).
# Off unless both are set: e.g. ONEBOX_API_BASE_URL=https://<host>/storefront and ONEBOX_API_KEY =
# the store's SITE_DOMAIN key (the old storefront's XAPIKEY). ONEBOX_DOMAIN_KEY = its DOMAIN_KEY.
ONEBOX_API_BASE_URL = os.environ.get('ONEBOX_API_BASE_URL', '').strip().rstrip('/')
if len(__import__('sys').argv) > 1 and __import__('sys').argv[1] == 'test':
    ONEBOX_API_BASE_URL = ''  # tests never reach 1Boxoffice, whatever .env says (test_onebox mocks it)
ONEBOX_API_KEY = os.environ.get('ONEBOX_API_KEY', '').strip()
ONEBOX_DOMAIN_KEY = os.environ.get('ONEBOX_DOMAIN_KEY', '').strip()
# Safety switch, OFF by default: while off, partner / affiliate carts open and show on 1Boxoffice,
# but checkout step 1 (which creates the 1Boxoffice booking and may hold with a supplier) and the
# payment step are refused before anything is sent. Turn on only where real orders are intended (live).
ONEBOX_ORDERS_ENABLED = _env_bool('ONEBOX_ORDERS_ENABLED', default=False)
# metadata.source on the 1Boxoffice PaymentIntent (the old storefront sent its store name).
ONEBOX_PAYMENT_SOURCE = os.environ.get('ONEBOX_PAYMENT_SOURCE', '').strip() or 'tixtransfer'
# Fulfilment webhooks carry the ticket PDFs base64-encoded in the body.
SEATSBROKERS_WEBHOOK_MAX_BYTES = int(os.environ.get('SEATSBROKERS_WEBHOOK_MAX_BYTES', str(50 * 1024 * 1024)))
# Ticket files from fulfilment are private and served only through signed links / the admin.
# TICKET_STORAGE=local keeps them in TICKET_FILES_ROOT on this server (local dev, single server);
# TICKET_STORAGE=s3 puts them in the AWS bucket below under TICKET_S3_PREFIX (staging / production).
TICKET_FILES_ROOT = os.environ.get('TICKET_FILES_ROOT', '').strip() or str(BASE_DIR / 'private_media' / 'tickets')
# Customer listings (My Account → My Listings): ticket files sellers upload. Local folder, or
# '<TICKET_S3_PREFIX>/listings' when TICKET_STORAGE=s3. 8 MB keeps uploads under the storefront's
# 10 MB request-body limit.
LISTING_FILES_ROOT = os.environ.get('LISTING_FILES_ROOT', '').strip() or str(BASE_DIR / 'private_media' / 'listings')
LISTING_MAX_FILE_BYTES = int(os.environ.get('LISTING_MAX_FILE_BYTES', str(8 * 1024 * 1024)))
# A seller's guarantee hold is placed off-session; Stripe card authorisations last about 7 days.
LISTING_HOLD_DAYS = int(os.environ.get('LISTING_HOLD_DAYS', '7'))
# Approved customer listings are also published to SeatsBrokers through its Seller API, as the
# 1boxoffice team user under trade@1boxoffice.ae (its API key: SeatsBrokers portal → Settings → My
# Team → user → Generate API Key). Off unless switched on and a key is set.
LISTINGS_SB_SYNC_ENABLED = _env_bool('LISTINGS_SB_SYNC_ENABLED', default=False)
SEATSBROKERS_SELLER_API_BASE_URL = os.environ.get(
    'SEATSBROKERS_SELLER_API_BASE_URL', 'https://sandbox-sellerapi.seatsbrokers.com').strip().rstrip('/')
SEATSBROKERS_SELLER_API_KEY = os.environ.get('SEATSBROKERS_SELLER_API_KEY', '').strip()
SEATSBROKERS_SELLER_API_TIMEOUT = int(os.environ.get('SEATSBROKERS_SELLER_API_TIMEOUT', '20'))
# Ticket PDFs are attached to the "your tickets" email up to this total size; links are always included.
TICKET_EMAIL_ATTACH_LIMIT = int(os.environ.get('TICKET_EMAIL_ATTACH_LIMIT', str(8 * 1024 * 1024)))
CART_ABANDONMENT_EMAILS_ENABLED = _env_bool('CART_ABANDONMENT_EMAILS_ENABLED', default=False)
CART_ABANDONMENT_ALERT_EMAIL = os.environ.get('CART_ABANDONMENT_ALERT_EMAIL', '').strip()
FRONTEND_URL = os.environ.get('FRONTEND_URL', 'http://localhost:3002').strip().rstrip('/')

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
    if host.strip()
]
_allow_ngrok = os.environ.get('ALLOW_NGROK', 'True' if DEBUG else 'False') == 'True'
if DEBUG and _allow_ngrok:
    ALLOWED_HOSTS.extend(['.ngrok-free.dev', '.ngrok.io', '.ngrok.app'])

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get('CSRF_TRUSTED_ORIGINS', '').split(',')
    if origin.strip()
]
if DEBUG and _allow_ngrok:
    CSRF_TRUSTED_ORIGINS.extend(
        [
            'https://*.ngrok-free.dev',
            'https://*.ngrok.io',
            'https://*.ngrok.app',
        ]
    )

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'django_filters',
    'corsheaders',
    'api',
    'dashboard',
    'cms.apps.CmsConfig',
    'checkout',
    'listings',
    'notifications',
    'storefront.apps.StorefrontConfig',
]

MIDDLEWARE = [
    'cms.not_found.NotFoundMiddleware',
    'cms.write_audit.AuditContextMiddleware',
    'cms.middleware.AdminSaveCacheMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.gzip.GZipMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'api.middleware.ApiKeyMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'cms.middleware.LocaleMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
            # `money` / `currency_symbol` filters for email templates (also ones edited in the admin).
            'builtins': ['notifications.templatetags.email_format'],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

_redis_url = (os.environ.get('REDIS_URL') or os.environ.get('CACHE_URL') or '').strip()
# REDIS_URL takes precedence; split settings also support shared ElastiCache hosts.
if not _redis_url and os.environ.get('REDIS_HOST', '').strip():
    from urllib.parse import quote
    _redis_password = os.environ.get('REDIS_PASSWORD', '').strip()
    if _redis_password.lower() in ('null', 'none'):
        _redis_password = ''
    _redis_username = os.environ.get('REDIS_USERNAME', '').strip()
    _redis_auth = ''
    if _redis_password:
        _redis_auth = f'{quote(_redis_username, safe="")}:{quote(_redis_password, safe="")}@'
    _redis_scheme = 'rediss' if _env_bool('REDIS_TLS', default=False) else 'redis'
    _redis_url = (
        f'{_redis_scheme}://{_redis_auth}{os.environ["REDIS_HOST"].strip()}:'
        f'{int(os.environ.get("REDIS_PORT", "6379"))}/{int(os.environ.get("REDIS_DB", "0"))}'
    )
if _redis_url:
    from redis.backoff import NoBackoff
    from redis.retry import Retry
    CACHES = {
        'default': {
            'BACKEND': 'config.cache_backend.ObservableRedisCache',
            'LOCATION': _redis_url,
            'KEY_PREFIX': os.environ.get('REDIS_PREFIX') or 'tixtransfer_',
            'OPTIONS': {
                'socket_connect_timeout': float(os.environ.get('REDIS_CONNECT_TIMEOUT', '0.5')),
                'socket_timeout': float(os.environ.get('REDIS_SOCKET_TIMEOUT', '1.0')),
                'retry': Retry(NoBackoff(), 1),
                'retry_on_timeout': True,
                'max_connections': int(os.environ.get('REDIS_MAX_CONNECTIONS', '50')),
                'health_check_interval': int(os.environ.get('REDIS_HEALTH_CHECK_INTERVAL', '30')),
            },
        },
    }
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'tixtransfer-default',
        },
    }

# Public CMS API: full page JSON cache + catalog directory indexes (seconds).
CMS_PUBLIC_API_CACHE_TTL = int(os.environ.get('CMS_PUBLIC_API_CACHE_TTL', '600'))
CMS_CATALOG_INDEX_CACHE_TTL = int(os.environ.get('CMS_CATALOG_INDEX_CACHE_TTL', '600'))
# Most often stock/price changes from live ticket checks may rotate the public CMS cache (seconds;
# 0 = every change). Each rotation makes every page structure rebuild; prices on cards are
# overlaid live per response regardless. See cms/public_cache.py rotate_for_inventory.
CMS_INVENTORY_BUMP_INTERVAL = int(os.environ.get('CMS_INVENTORY_BUMP_INTERVAL', '60'))
# Never default-on: live SeatsBrokers card prices time out Gunicorn on sandbox.
CMS_LIVE_EVENT_PRICES = _env_bool('CMS_LIVE_EVENT_PRICES', default=False)
# Public copy shows Trustpilot's current rating and review count (cms/trustpilot_live.py).
# Test runs never call Trustpilot; set TRUSTPILOT_LIVE_STATS=0 to turn the lookup off elsewhere.
TRUSTPILOT_LIVE_STATS = _env_bool('TRUSTPILOT_LIVE_STATS', default='test' not in sys.argv)
# Event card prices (api/services/event_inventory.py get_inventory_summaries): a card's last
# SeatsBrokers check counts as fresh this long, after which it's still shown while refreshed in
# the background; it's kept this long; and this many checks run at once per API process.
EVENT_PRICE_FRESH_SECONDS = int(os.environ.get('EVENT_PRICE_FRESH_SECONDS', '120'))
EVENT_PRICE_KEEP_SECONDS = int(os.environ.get('EVENT_PRICE_KEEP_SECONDS', str(6 * 3600)))
EVENT_PRICE_PARALLEL_CHECKS = int(os.environ.get('EVENT_PRICE_PARALLEL_CHECKS', '4'))
EVENT_PRICE_PARALLEL_REFRESHES = int(os.environ.get('EVENT_PRICE_PARALLEL_REFRESHES', '2'))
# Revalidate on every storefront request so hide/show and CMS edits match the API.
# Django/Redis still caches the expensive serialize; HTTP must not serve a stale JSON body.
CMS_HTTP_CACHE_CONTROL = os.environ.get(
    'CMS_HTTP_CACHE_CONTROL',
    'no-store, no-cache, must-revalidate, max-age=0',
)

_db_conn_max_age = os.environ.get('DB_CONN_MAX_AGE', '60')
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': os.environ['DB_NAME'],
        'USER': os.environ['DB_USER'],
        'PASSWORD': os.environ['DB_PASSWORD'],
        'HOST': os.environ.get('DB_HOST', '127.0.0.1'),
        'PORT': os.environ.get('DB_PORT', '3306'),
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES', default_storage_engine=INNODB",
        },
        **(
            {'CONN_MAX_AGE': int(_db_conn_max_age)}
            if _db_conn_max_age.strip().isdigit()
            else {}
        ),
    },
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
def _default_site_images_root() -> Path:
    env = os.environ.get('SITE_IMAGES_ROOT', '').strip()
    if env:
        return Path(env).expanduser()
    for candidate in (
        BASE_DIR / 'site_images',
        BASE_DIR / 'tmp-site-images',
    ):
        if candidate.is_dir():
            return candidate
    return BASE_DIR / 'tmp-site-images'


SITE_IMAGES_ROOT = _default_site_images_root()
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
PUBLIC_API_BASE_URL = os.environ.get('PUBLIC_API_BASE_URL', '').strip()

AWS_STORAGE_BUCKET_NAME = os.environ.get('AWS_STORAGE_BUCKET_NAME', os.environ.get('AWS_BUCKET_NAME', '')).strip()
AWS_S3_REGION_NAME = os.environ.get('AWS_S3_REGION_NAME', os.environ.get('AWS_REGION', 'eu-west-2')).strip()
AWS_BUCKET_FOLDER = os.environ.get('AWS_BUCKET_FOLDER', 'backend-uploads/v3').strip().strip('/')
AWS_ACCESS_KEY_ID = os.environ.get('AWS_ACCESS_KEY_ID', '').strip()
AWS_SECRET_ACCESS_KEY = os.environ.get('AWS_SECRET_ACCESS_KEY', '').strip()


def _aws_media_public_base() -> str:
    raw = os.environ.get('AWS_USE_PATH_ENDPOINT', '').strip()
    folder = AWS_BUCKET_FOLDER
    if raw:
        return raw.rstrip('/').replace('${AWS_BUCKET_FOLDER}', folder)
    if AWS_STORAGE_BUCKET_NAME:
        return f'https://{AWS_STORAGE_BUCKET_NAME}.s3.{AWS_S3_REGION_NAME}.amazonaws.com/{folder}'
    return ''


AWS_MEDIA_PUBLIC_BASE = _aws_media_public_base()
AWS_S3_CUSTOM_DOMAIN = ''
if AWS_STORAGE_BUCKET_NAME and AWS_MEDIA_PUBLIC_BASE.startswith('https://'):
    host = AWS_MEDIA_PUBLIC_BASE.removeprefix('https://').split('/', 1)[0]
    AWS_S3_CUSTOM_DOMAIN = host

USE_S3_CMS_MEDIA = _env_bool(
    'USE_S3_CMS_MEDIA',
    default=bool(AWS_STORAGE_BUCKET_NAME and AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY),
)

# Delivered tickets in S3 — same bucket and keys as CMS media, in a `private` folder (no ACL). The bucket
# policy makes backend-uploads/* public, so the folder is only private because of an explicit bucket-policy
# Deny on <AWS_BUCKET_FOLDER>/private/* — `manage.py check_ticket_storage` verifies that.
TICKET_STORAGE = os.environ.get('TICKET_STORAGE', 'local').strip().lower()
TICKET_S3_BUCKET = os.environ.get('TICKET_S3_BUCKET', '').strip() or AWS_STORAGE_BUCKET_NAME
TICKET_S3_PREFIX = os.environ.get('TICKET_S3_PREFIX', f'{AWS_BUCKET_FOLDER}/private/tickets').strip().strip('/')
# Public hosts in front of the bucket (CloudFront) that check_ticket_storage must find blocked.
TICKET_PUBLIC_CHECK_HOSTS = [
    h.strip() for h in os.environ.get('TICKET_PUBLIC_CHECK_HOSTS', 'media.1boxoffice.com').split(',') if h.strip()
]
if TICKET_STORAGE not in ('local', 's3'):
    raise ImproperlyConfigured("TICKET_STORAGE must be 'local' or 's3'.")
if TICKET_STORAGE == 's3':
    if not (TICKET_S3_BUCKET and AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY and TICKET_S3_PREFIX):
        raise ImproperlyConfigured('TICKET_STORAGE=s3 needs the AWS bucket, AWS keys and TICKET_S3_PREFIX.')
    if 'private' not in TICKET_S3_PREFIX.split('/'):
        raise ImproperlyConfigured(
            "TICKET_S3_PREFIX must be inside a 'private' folder (the one the bucket-policy Deny covers).")

STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}
if USE_S3_CMS_MEDIA:
    AWS_DEFAULT_ACL = None
    AWS_S3_OBJECT_PARAMETERS = {
        'CacheControl': 'max-age=86400',
    }
    STORAGES['cms_media'] = {
        'BACKEND': 'cms.storage.S3CmsMediaStorage',
        'OPTIONS': {
            'access_key': AWS_ACCESS_KEY_ID,
            'secret_key': AWS_SECRET_ACCESS_KEY,
            'bucket_name': AWS_STORAGE_BUCKET_NAME,
            'region_name': AWS_S3_REGION_NAME,
            'location': AWS_BUCKET_FOLDER,
            'default_acl': None,
            'querystring_auth': False,
            'custom_domain': AWS_S3_CUSTOM_DOMAIN or None,
        },
    }

WHITENOISE_USE_FINDERS = DEBUG
WHITENOISE_AUTOREFRESH = DEBUG

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_BROWSER_XSS_FILTER = True
    X_FRAME_OPTIONS = 'DENY'

    if os.environ.get('DISABLE_SSL_REDIRECT', '').lower() != 'true':
        SECURE_SSL_REDIRECT = True

    _hsts_seconds = os.environ.get('SECURE_HSTS_SECONDS', '31536000')
    if _hsts_seconds.strip().isdigit() and int(_hsts_seconds) > 0:
        SECURE_HSTS_SECONDS = int(_hsts_seconds)
        SECURE_HSTS_INCLUDE_SUBDOMAINS = (
            os.environ.get('SECURE_HSTS_INCLUDE_SUBDOMAINS', 'True') == 'True'
        )
        SECURE_HSTS_PRELOAD = os.environ.get('SECURE_HSTS_PRELOAD', 'False') == 'True'


class JsonStdoutFormatter(logging.Formatter):
    """One JSON object per line for CloudWatch / structured log collectors."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            'timestamp': self.formatTime(record, self.datefmt),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
        }
        if record.exc_info:
            payload['exc_info'] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


_LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO').upper()

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'json': {
            '()': 'config.settings.JsonStdoutFormatter',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'json',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': _LOG_LEVEL,
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': _LOG_LEVEL,
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
    },
}

REST_FRAMEWORK = {
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
        *(
            ['rest_framework.renderers.BrowsableAPIRenderer']
            if DEBUG
            else []
        ),
    ],
    'DEFAULT_PARSER_CLASSES': [
        'rest_framework.parsers.JSONParser',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.AllowAny',
    ],
    'DEFAULT_PAGINATION_CLASS': 'api.pagination.StandardPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': os.environ.get('API_THROTTLE_ANON', '120/min'),
        'auth_login': os.environ.get('API_THROTTLE_AUTH_LOGIN', '10/min'),
        'auth_signup': os.environ.get('API_THROTTLE_AUTH_SIGNUP', '5/min'),
        'auth_refresh': os.environ.get('API_THROTTLE_AUTH_REFRESH', '30/min'),
        'auth_forgot': os.environ.get('API_THROTTLE_AUTH_FORGOT', '5/min'),
        'newsletter_subscribe': os.environ.get('API_THROTTLE_NEWSLETTER', '20/min'),
        'seller_application': '5/hour',
        'contact_us': os.environ.get('API_THROTTLE_CONTACT_US', '5/min'),
        'request_ticket': os.environ.get('API_THROTTLE_REQUEST_TICKET', '10/min'),
        'cart_create': os.environ.get('API_THROTTLE_CART_CREATE', '20/min'),
        'cart_hold': os.environ.get('API_THROTTLE_CART_HOLD', '10/min'),
        'cart_payment': os.environ.get('API_THROTTLE_CART_PAYMENT', '20/min'),
        'listing_write': os.environ.get('API_THROTTLE_LISTING_WRITE', '30/hour'),
        'listing_upload': os.environ.get('API_THROTTLE_LISTING_UPLOAD', '60/hour'),
    },
    'EXCEPTION_HANDLER': 'api.exceptions.custom_exception_handler',
    'DATETIME_FORMAT': '%Y-%m-%dT%H:%M:%SZ',
}

CORS_ALLOW_HEADERS = (*default_headers, 'x-api-key')
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get('CORS_ALLOWED_ORIGINS', 'http://localhost:3002').split(',')
    if origin.strip()
]

if DEBUG and _allow_ngrok:
    CORS_ALLOWED_ORIGIN_REGEXES = [
        r'^https://.*\.ngrok-free\.dev$',
        r'^https://.*\.ngrok\.io$',
        r'^https://.*\.ngrok\.app$',
    ]

LOGIN_URL = '/admin/login/'
LOGIN_REDIRECT_URL = '/admin/dashboard/'

SEATSBROKERS_API_BASE_URL = os.environ.get(
    'SEATSBROKERS_API_BASE_URL',
    'https://sandbox-externalapi.seatsbrokers.com',
)
SEATSBROKERS_API_TOKEN = os.environ.get('SEATSBROKERS_API_TOKEN', '')

# Catalog/search APIs: Postman and integrations send header ``x-api-key`` (alias env X_API_KEY).
# Primary secret is ``cms.SiteConfiguration`` (admin → /admin/settings/api-key/). Env is bootstrap-only.
API_KEY = (os.environ.get('API_KEY') or os.environ.get('X_API_KEY') or '').strip()
# When False, ``ApiKeyMiddleware`` does not require ``x-api-key`` (default off in DEBUG, on in production).
API_KEY_ENFORCE = _env_bool('API_KEY_ENFORCE', default=not DEBUG)
API_KEY_PROTECTED_PREFIX = '/api/'
# Public without key: load-balancer health probes only.
API_KEY_EXEMPT_PATH_PREFIXES = tuple(
    prefix.strip()
    for prefix in os.environ.get(
        'API_KEY_EXEMPT_PATH_PREFIXES',
        # Webhooks authenticate with the sender's signature instead (Stripe-Signature).
        '/api/health/,/api/webhooks/',
    ).split(',')
    if prefix.strip()
)

DEFAULT_STORE_ID = int(os.environ.get('DEFAULT_STORE_ID', '1'))

# Storefront language preference (set when client calls CMS/catalog APIs with ?lang=)
# Customer JWT (storefront login / signup / forgot password). Admin UI stays session-based.
JWT_SIGNING_KEY = os.environ.get('JWT_SIGNING_KEY', SECRET_KEY)
JWT_ACCESS_MINUTES = int(os.environ.get('JWT_ACCESS_MINUTES', '15'))
JWT_REFRESH_DAYS = int(os.environ.get('JWT_REFRESH_DAYS', '14'))
PASSWORD_RESET_MINUTES = int(os.environ.get('PASSWORD_RESET_MINUTES', '60'))
OTP_EXPIRE_MINUTES = int(os.environ.get('OTP_EXPIRE_MINUTES', '15'))
OTP_LENGTH = int(os.environ.get('OTP_LENGTH', '6'))
OTP_MAX_ATTEMPTS = int(os.environ.get('OTP_MAX_ATTEMPTS', '5'))
FRONTEND_URL = os.environ.get('FRONTEND_URL', 'http://localhost:3002').rstrip('/')
# Public sitemaps exclude noindex pages on every host.
# true = list a CMS page in the Arabic sitemap (and emit en/ar hreflang) only after its Arabic release is published.
# Default false: every published, indexable page is listed in Arabic with hreflang, as on the live site.
SEO_ARABIC_REQUIRES_RELEASE = os.environ.get('SEO_ARABIC_REQUIRES_RELEASE', 'false').strip().lower() in ('1', 'true', 'yes')
# Shared with the storefront (its REVALIDATE_SECRET): on every CMS change the API calls
# FRONTEND_REVALIDATE_URL (default <FRONTEND_URL>/api/revalidate) so cached menus refresh at once.
# Empty = no call (the storefront then refreshes its menus within a minute).
REVALIDATE_SECRET = os.environ.get('REVALIDATE_SECRET', '').strip()
FRONTEND_REVALIDATE_URL = os.environ.get('FRONTEND_REVALIDATE_URL', '').strip() or f'{FRONTEND_URL}/api/revalidate'
# manage.py warm_storefront_pages: storefront origin to request pages from (default FRONTEND_URL),
# and the Host header to send when that origin is an internal address such as http://127.0.0.1:3000.
CACHE_WARM_BASE_URL = os.environ.get('CACHE_WARM_BASE_URL', '').strip().rstrip('/')
CACHE_WARM_HOST = os.environ.get('CACHE_WARM_HOST', '').strip()
EMAIL_BACKEND = os.environ.get(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend' if DEBUG else 'django.core.mail.backends.smtp.EmailBackend',
)
EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'True') == 'True'
_default_from_address = os.environ.get('DEFAULT_FROM_EMAIL', 'noreply@localhost').strip()
_default_from_name = os.environ.get('DEFAULT_FROM_NAME', 'Tixtransfer').strip()
if _default_from_name:
    DEFAULT_FROM_EMAIL = f'{_default_from_name} <{_default_from_address}>'
else:
    DEFAULT_FROM_EMAIL = _default_from_address

# Testing safeguard: when set, EVERY email from this API goes only to this address (the real
# backend still delivers it; recipients are replaced — see api/email_redirect.py). Set it locally
# and on any test environment; leave it unset on staging / production so customers get their mail.
EMAIL_TEST_RECIPIENT = os.environ.get('EMAIL_TEST_RECIPIENT', '').strip()
EMAIL_DELIVERY_BACKEND = EMAIL_BACKEND
if EMAIL_TEST_RECIPIENT:
    EMAIL_BACKEND = 'api.email_redirect.TestRecipientEmailBackend'
# SMTP socket timeout (seconds) for every email; SELLER_APPLICATION_EMAIL_TIMEOUT is the old name.
EMAIL_TIMEOUT = int(os.environ.get('EMAIL_TIMEOUT') or os.environ.get('SELLER_APPLICATION_EMAIL_TIMEOUT') or '15')
# Delivery attempts before an email is marked failed (retries back off 2, 4, 8, 16, 32 min).
EMAIL_MAX_ATTEMPTS = int(os.environ.get('EMAIL_MAX_ATTEMPTS', '6'))
# Emails sent from requests and webhooks (notifications.services.send_later) are delivered in a
# background thread after commit, so nobody waits for the mail server.
EMAIL_SEND_IN_BACKGROUND = os.environ.get('EMAIL_SEND_IN_BACKGROUND', 'True') == 'True'
# Team alert when an order's tickets aren't delivered this many hours before the event.
LATE_TICKETS_ALERT_HOURS = int(os.environ.get('LATE_TICKETS_ALERT_HOURS', '48'))
# Seller reminder this many days before a sold listing's in-hand date when files are missing.
LISTING_UPLOAD_REMINDER_DAYS = int(os.environ.get('LISTING_UPLOAD_REMINDER_DAYS', '2'))

LOCALE_COOKIE_NAME = os.environ.get('LOCALE_COOKIE_NAME', 'site_locale')
LOCALE_COOKIE_MAX_AGE = int(os.environ.get('LOCALE_COOKIE_MAX_AGE', str(60 * 60 * 24 * 365)))
LOCALE_COOKIE_SAMESITE = os.environ.get('LOCALE_COOKIE_SAMESITE', 'Lax')
LOCALE_COOKIE_SECURE = os.environ.get('LOCALE_COOKIE_SECURE', 'False' if DEBUG else 'True') == 'True'

AUTO_TRANSLATE_ENABLED = os.environ.get('AUTO_TRANSLATE_ENABLED', 'False') == 'True'
AUTO_TRANSLATE_LOCALES = os.environ.get('AUTO_TRANSLATE_LOCALES', 'ar')
TRANSLATION_BACKEND = os.environ.get('TRANSLATION_BACKEND', 'google')
AWS_TRANSLATE_REGION = os.environ.get('AWS_TRANSLATE_REGION', 'eu-west-1')
# Pause between Google Translate batch requests in backfill_catalog_translations (seconds).
TRANSLATION_BACKFILL_DELAY = float(os.environ.get('TRANSLATION_BACKFILL_DELAY', '1.0'))

# Server-only Search Console OAuth credentials; never expose in templates or public APIs.
GSC_PROPERTY = os.getenv('GSC_PROPERTY', '')
GSC_CLIENT_ID = os.getenv('GSC_CLIENT_ID', '')
GSC_CLIENT_SECRET = os.getenv('GSC_CLIENT_SECRET', '')
GSC_REFRESH_TOKEN = os.getenv('GSC_REFRESH_TOKEN', '')

# Seller receipts use the existing SMTP backend and test-recipient safeguard.
SELLER_APPLICATION_FROM_EMAIL = os.environ.get('SELLER_APPLICATION_FROM_EMAIL', 'Tixtransfer <noreply@localhost>')
SELLER_APPLICATION_ADMIN_EMAIL = os.environ.get('SELLER_APPLICATION_ADMIN_EMAIL', 'admin@localhost')

SELLER_APPLICATION_EMAIL_BACKGROUND = os.environ.get('SELLER_APPLICATION_EMAIL_BACKGROUND', 'True') == 'True'

# Optional Apache storefront document-root target, accessible from this backend host.
# Leave blank for hosts that do not use .htaccess; never point at the API project.
STOREFRONT_HTACCESS_PATH = os.environ.get("STOREFRONT_HTACCESS_PATH", "").strip()


# Development-only convenience: production continues to use its supervised worker.
CATALOG_SYNC_AUTOSTART = os.environ.get(
    'CATALOG_SYNC_AUTOSTART',
    '0',
).lower() in ('1', 'true', 'yes')

# Public ownership key for optional IndexNow notifications. Never changes robots directives.
INDEXNOW_KEY = os.getenv('INDEXNOW_KEY', '')

# Editorial scraping is separate from routine supplier data synchronization.
CATALOG_SYNC_IMPORT_EVENT_COPY = _env_bool('CATALOG_SYNC_IMPORT_EVENT_COPY', default=False)

# Sitemap URLs follow the deployment origin; defaults to the storefront URL.
SITEMAP_BASE_URL = os.environ.get("SITEMAP_BASE_URL", "").strip().rstrip("/")
# true (default): /sitemap/<lang>/main.xml is the fixed list of core pages, as on www.1boxoffice.com
# (cms/api/sitemap_views.py STATIC_MAIN_PATHS). false: main.xml lists the CMS pages of group "main".
SITEMAP_STATIC_MAIN = os.environ.get("SITEMAP_STATIC_MAIN", "true").strip().lower() in ("1", "true", "yes")

# Explicit staging instrumentation; disabled in all other environments.
DEPLOYMENT_ENV = os.environ.get('DEPLOYMENT_ENV', '')
PERFORMANCE_PROFILING = os.environ.get('PERFORMANCE_PROFILING', '0') == '1'
if DEPLOYMENT_ENV == 'staging' and PERFORMANCE_PROFILING:
    MIDDLEWARE.insert(0, 'api.profiling.StagingProfilingMiddleware')

# Enable only after full publication/invalidation coverage is validated.
PUBLIC_READ_LONG_CACHE_ENABLED = os.environ.get('PUBLIC_READ_LONG_CACHE_ENABLED', '0') == '1'

# Enable temporarily when measuring cache hit rates; per-URL counters expire after 24h.
CMS_CACHE_OBSERVABILITY = _env_bool('CMS_CACHE_OBSERVABILITY', default=False)

CMS_FILL_LOCK_SECONDS = float(os.environ.get('CMS_FILL_LOCK_SECONDS', '30'))


# Shared storefront content cache and signed invalidation delivery.
STOREFRONT_REDIS_URL = os.getenv('STOREFRONT_REDIS_URL', _redis_url)
STOREFRONT_CACHE_PREFIX = os.getenv('STOREFRONT_CACHE_PREFIX', 'tt:local:storefront:v1')
STOREFRONT_REVALIDATE_URL = os.getenv('STOREFRONT_REVALIDATE_URL', '')
STOREFRONT_REVALIDATE_SECRET = os.getenv('STOREFRONT_REVALIDATE_SECRET', '')
STOREFRONT_SHARED_CACHE_REQUIRED = _env_bool('STOREFRONT_SHARED_CACHE_REQUIRED', default=not DEBUG)
CACHES['storefront'] = ({
    'BACKEND': 'django.core.cache.backends.redis.RedisCache',
    'LOCATION': STOREFRONT_REDIS_URL,
    'KEY_PREFIX': STOREFRONT_CACHE_PREFIX + ':django',
    'OPTIONS': {'socket_connect_timeout': 0.3, 'socket_timeout': 0.5},
} if STOREFRONT_REDIS_URL else {
    'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    'LOCATION': 'tixtransfer-storefront-dev',
})
