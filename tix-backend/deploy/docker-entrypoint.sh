#!/bin/sh
set -e
cd "$(dirname "$0")/.."
# Apply the release schema before starting workers, including storefront file settings.
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py warm_cms_public_cache --layout-on-startup || echo "Layout warmup failed" >&2
exec gunicorn -c deploy/gunicorn.conf.py
