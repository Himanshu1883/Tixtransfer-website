# Tixtransfer

One repository for the Tixtransfer website and API.

```text
tixtransfer/
├── tix-backend/   # Django API, administration, and MySQL configuration
└── tix-frontend/  # Next.js storefront
```

## Local setup

Backend (terminal 1):

```sh
cd tix-backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Configure .env from .env.example on a fresh checkout.
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

Frontend (terminal 2):

```sh
cd tix-frontend
npm ci
# Configure .env.local from .env.example on a fresh checkout.
npm run dev
```

Local environment files are already configured on this development machine.
The frontend is http://localhost:3002; administration is http://127.0.0.1:8000/admin/.
Create your first administrator with `python manage.py create_admin --email you@example.com --password YOUR_PASSWORD` in tix-backend.
The backend connects to the local `tixtransfer` MySQL database, whose business tables are empty.
Credentials and databases are not included in Git.

Set frontend `BACKEND_URL` to the Django origin, `BACKEND_API_KEY` to its `API_KEY`,
and `BACKEND_PUBLIC_URL` to the browser-accessible backend origin for uploaded images.
Keep the API key server-side. Configure Django hosts and origins for production.

The connected flow is catalog browsing → local event details → ticket requests.
Catalog data comes from Django; no preview fixtures are used. Ticket requests do not
reserve inventory or take payment. Checkout and account UI screens remain future work;
the backend APIs are retained. Legal/support footer links still use the existing website.

## Checks and deployment

Run `python manage.py check` in tix-backend and `npm run typecheck` / `npm run build`
in tix-frontend. Deploy Next.js with project root **tix-frontend** and Django with
project root **tix-backend**. See [backend setup](tix-backend/README.md) for more detail.
