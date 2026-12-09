# Tixtransfer backend

Django / Django REST Framework backend with catalog, CMS, checkout, seller listings,
notifications, and the existing API flows. The original source project is unchanged.

## Database

This project loads `.env` from its root. The local MySQL connection uses database
`tixtransfer` on `127.0.0.1:3306`. Credentials stay in the ignored `.env` file.
The schema contains 91 tables; business records are empty. Django migration history,
content types, and permission definitions are retained. No old administrator was copied.

## Run locally

```sh
source .venv/bin/activate
python manage.py check
python manage.py migrate
python manage.py create_admin --email you@example.com --password YOUR_PASSWORD
python manage.py runserver
```

Admin: `/admin/`. Health: `/api/health/`.
Protected API requests require the `x-api-key` value configured in `.env`.
For a fresh Python environment, run `python3 -m venv .venv` then
`.venv/bin/python -m pip install -r requirements.txt`.

## Project layout

- `api/`: catalog, customer accounts, API endpoints, and supplier services.
- `cms/`: pages, content, translations, and shared CMS helpers.
- `dashboard/`: administration interface.
- `checkout/`: carts, bookings, payments, and fulfilment.
- `listings/`: seller listings.
- `notifications/`: email templates and delivery.
- `config/`: Django configuration and routes.
- Each app's `migrations/`: required database schema history.

Test suites, standalone seed commands, unused seed files, old reports, scripts, and
Postman exports have been removed. Required helpers under `cms/content/`, translation
resources, and default assets remain because runtime features use them. Those helpers
still contain inherited content defaults; site-specific content needs configuration.

Payment, supplier booking, live email, S3, and automatic catalog syncing are disabled
locally until Tixtransfer integrations are configured. Emails use the console backend.
The Git repository tracks both the Django backend in `tix-backend/` and the Next.js frontend
in `tix-frontend/`, preserving the original frontend commit history.

## Deployment

`Dockerfile` and `docker-compose.yml` provide an optional separate MySQL environment.
Compose uses its own `tixtransfer` database on host port 3307; it does not use the
existing host database on port 3306. Legacy systemd, nginx, and cron deployment configurations have been removed.
Configure production hosting separately; never copy the source site's live credentials.

## Frontend

The Next.js storefront is in `../tix-frontend/` and runs at http://localhost:3002.
Start Django on port 8000 in one terminal, then in another:

```sh
cd ../tix-frontend
npm ci
cp .env.example .env.local
# Set BACKEND_API_KEY to the backend .env API_KEY (keep this server-side).
npm run dev
```

Local `.env.local` is already configured on the development machine. On another machine,
configure `BACKEND_URL`, `BACKEND_API_KEY`, and browser-accessible `BACKEND_PUBLIC_URL`.
Set the Django `FRONTEND_URL`, `ALLOWED_HOSTS`, CORS and CSRF origins for deployment.
Run `npm run typecheck` and `npm run build` from `tix-frontend/` before deploying.
Deploy Next.js with `tix-frontend/` as its project root and Django from `tix-backend/`.

Catalog lists, navigation, search and event pages read Django through server-side requests.
The frontend's bundled sample catalog has been removed. A clean database intentionally
shows no events; manage catalog content in `/admin/`. The API key is never included in
browser code. Relative backend image URLs use `BACKEND_PUBLIC_URL`.
Event cards open local detail pages with ticket requests submitted to Django. Requests
do not reserve inventory or take payment. Checkout/account screens are not present in
this frontend yet; the corresponding backend APIs remain available for future UI work.
Footer legal/support links still point to the existing public TixTransfer website.

## Supplier API setup

Open `/admin/config/` (Settings → API & sync) with a backend administrator account.
Paste the SeatsBrokers-compatible base URL and API key, then choose **Save & sync**.
Credentials are encrypted in `api_connections`; sync runs and progress are stored in
`catalog_sync_runs`. A blank key field preserves the stored key. Sync updates catalog
records by provider ID without clearing existing data.

Local `.env` uses `CATALOG_SYNC_AUTOSTART=1`, which starts a one-shot worker after an
explicit sync request. For production and scheduled daily sync, supervise
`python manage.py catalog_sync_worker` continuously. The existing supplier schema is
required; unrelated providers need an adapter. Keep Django's `SECRET_KEY` stable so
stored API credentials remain decryptable. No real supplier connection is preconfigured.

### Storefront URLs

Storefront links use the live Tixtransfer URL patterns: `/en/premier-league-tickets`,
`/en/arsenal-tickets`, `/en/concert/<artist>-tickets`, `/en/city/<city>-event-tickets`,
and `/en/stadiums/<venue>`. Event links use descriptive tournament/match slugs.
Duplicate event names receive `/event/<identifier>` so separate fixtures never share a booking target.
Existing internal guide URLs and `/en/events/<id>` redirect to their public destinations.
Directory/search aliases include `/en/tournament-tickets`, `/en/teams`, and `/en/advance-search`.

The read-only route map is cached by snapshot revision; it does not rename catalog records or change saved CMS references.
`storefront/reference_urls.json` records verified named links from the live site; unmatched catalog entries use the same URL patterns.
Restart the storefront worker after code updates to refresh canonical links in homepage/layout snapshots.
Public routes outside the rebuilt catalog (such as existing help/legal/account flows) are not recreated by this URL layer.
