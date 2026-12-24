# TikTok Shop Seller Dashboard: Live GMV

Near-real-time GMV, orders, AOV, hourly pacing, 30-day trend, top products, and recent orders for TikTok Shop sellers. The data comes from the TikTok Shop Partner API.

v1 covers one Southeast Asia seller account. The schema and jobs are already built for many accounts and countries.

| Part | Stack | Folder |
|---|---|---|
| Backend API + sync jobs | FastAPI, SQLAlchemy (SQLite or Postgres), APScheduler, Alembic | [`backend/`](backend/) |
| Dashboard | React, Vite, TanStack Query, Recharts, Tailwind | [`frontend/`](frontend/) |
| Reverse proxy configs | Caddy / nginx | [`deploy/`](deploy/) |
| Design docs | | [`docs/`](docs/) (start with [01-overview](docs/01-overview.md); product/promotion/marketing API research in [08](docs/08-marketing-product-promotion-apis.md)) |

---

## Prerequisites

- Python 3.11+
- Node.js 20+ and npm
- (Optional) Docker, if you want Postgres instead of SQLite
- (For real data) A TikTok Shop Partner Center app: app key, app secret, and the seller authorization link

## 1. Configure

Copy the example env file to the repo root. The backend reads `.env` from the repo root and from `backend/.env`.

```bash
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env
```

Generate a Fernet key (used to encrypt stored TikTok tokens) and paste it into `FERNET_KEY`:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Fill in at least these values:

| Variable | What it is |
|---|---|
| `TIKTOK_APP_KEY`, `TIKTOK_APP_SECRET` | From Partner Center → App & Service → your app |
| `TIKTOK_AUTH_URL` | The full seller authorization link (or set `TIKTOK_SERVICE_ID` instead) |
| `TIKTOK_REDIRECT_URI` | The redirect URL registered in Partner Center: `https://dataset-asean.e-genie.ai/callback` |
| `FERNET_KEY` | The key generated above |
| `ADMIN_TOKEN` | Optional static bearer secret. The dashboard now has a SQLite-backed email/password auth window by default; `ADMIN_TOKEN` can still be used as an alternative login method. |

You can skip the `TIKTOK_*` values if you only want to try the dashboard with demo data (see step 3).

The remaining settings (sync intervals, GMV definition, CORS) have working defaults. See the comments in [`.env.example`](.env.example) and [docs/06-gmv-definition.md](docs/06-gmv-definition.md).

## 2. Run the backend

```bash
cd backend
python -m venv .venv

# activate the venv
.venv\Scripts\activate             # Windows (PowerShell / cmd)
source .venv/Scripts/activate      # Windows (Git Bash)
source .venv/bin/activate          # macOS / Linux

pip install -r requirements-dev.txt    # or requirements.txt without the test tools
alembic upgrade head                   # create / migrate the database
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Check it works: <http://localhost:8000/api/health>. The interactive API docs are at <http://localhost:8000/docs>.

By default the database is a SQLite file at `backend/tiktok.db`. The scheduler (order sync every 10 s, analytics hourly, token refresh every 6 h) starts with the API. Set `ENABLE_SCHEDULER=false` to turn it off.

## 3. Get data into it

Choose one of these options.

**Option A: demo data (no TikTok credentials needed)**

```bash
cd backend
python -m scripts.seed_demo              # 30 days of fake orders; --days N to change
python -m scripts.seed_demo --remove     # delete the demo account and its data
```

**Option B: connect a real TikTok shop**

Run the backend; its OAuth routes are served by the same process as the API:

```bash
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://localhost:8000/login` and click **Authorize**. The code is exchanged for tokens automatically, and the last 30 days are backfilled.

Other `connect_shop` commands:

```bash
python -m scripts.connect_shop url                  # print the authorization link
python -m scripts.connect_shop exchange <code>      # exchange a code by hand
python -m scripts.connect_shop import-tokens tokens.json   # import tokens from the old Flask script
python -m scripts.connect_shop status               # show connected shops and token expiry
python -m scripts.connect_shop refresh              # refresh access tokens now
python -m scripts.connect_shop sync                 # run one order sync now
python -m scripts.connect_shop backfill --days 30   # re-pull history
```

See [docs/02-tiktok-setup.md](docs/02-tiktok-setup.md) for the full connect flow, HTTPS redirects, and webhooks.

## 4. Run the frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. Confirm Node.js 20 or newer with `node --version`. The Vite dev server proxies `/api` to `http://127.0.0.1:8000`, so the backend must be running. On first launch, use the **Create account** tab in the auth window to register a dashboard user (stored in SQLite with salted `scrypt` password hashes and SHA-256 hashed session tokens in the `users` and `user_sessions` tables). If `ADMIN_TOKEN` is set in `.env`, the auth window also lets you sign in with that token instead.

Set `VITE_REFRESH_MS` (default `10000`) to change how often the dashboard polls for new data.

## Authentication (SQLite-backed)

The dashboard includes a built-in auth window (**Sign in** / **Create account**) backed by the `users` and `user_sessions` tables (Alembic migration `0003`):

| Endpoint | Description |
|---|---|
| `GET /api/auth/status` | Returns `{ has_users, registration_open, admin_token_configured }` |
| `POST /api/auth/register` | Creates the **first (owner)** account (`email`, `password`, optional `name`). Automatically locked with `403 Forbidden` once a user exists |
| `POST /api/auth/login` | Verifies credentials and returns a 7-day session token |
| `GET /api/auth/me` | Returns the currently authenticated user |
| `POST /api/auth/logout` | Revokes the active session token |

Registration is only open on a fresh database to create the initial owner account. Once an account exists in SQLite, **Create account** is hidden in the UI and `POST /api/auth/register` returns `403 Forbidden`. All protected `/api/*` endpoints require a valid `Authorization: Bearer <token>` header.

## Adding more seller accounts

Every connected seller gets their own account. Each shop under an account (one per country) is synced separately.

1. Keep the dashboard backend running; it serves `/login` and `/callback` alongside `/api/*`.
2. In the dashboard, open **Accounts & sync** and click **+ Connect account**. TikTok's authorization page opens in a pop-up.
3. Log in as the new seller and click **Authorize**. The production callback stores the account, finds its shops, closes the pop-up, and refreshes the dashboard while backfilling 30 days of orders and analytics.
4. The new shops show up in the shop picker in the header, grouped by seller.

On the Accounts page you can also:

- **Turn sync on/off** for a single shop. A shop that is off is skipped by every sync job and hidden from the picker.
- **Refresh shops**: pull the seller's current shop list again, for example after they open a shop in a new country. New shops are backfilled automatically.
- **Disconnect** an account. This deletes it, its shops, and all their synced data from this dashboard. To revoke the app on TikTok's side, the seller does that in Seller Center.

If you re-authorize a seller that is already connected, its tokens are updated. It is not added a second time.

## Tests

```bash
cd backend
pytest
```

## Using Postgres instead of SQLite

```bash
docker compose up -d db
```

Then add this to `.env` and run the migrations again:

```env
DATABASE_URL=postgresql+asyncpg://tiktok:tiktok@localhost:5432/tiktok
```

```bash
cd backend && alembic upgrade head
```

## Deploying to a server

1. Build the frontend with `cd frontend && npm run build`. The output goes to `frontend/dist/`. Serve it from any static host or your reverse proxy.
2. Run one API process without `--reload`, for example `uvicorn app.main:app --host 127.0.0.1 --port 8000`. It serves the dashboard API and OAuth `/login` and `/callback` routes.
3. Put a TLS reverse proxy in front. It forwards `/api/*`, `/login`, and `/callback` to port 8000. Use the same public host as the dashboard, `dataset-asean.e-genie.ai`; see [`deploy/Caddyfile`](deploy/Caddyfile), [`deploy/nginx.conf`](deploy/nginx.conf), or [`deploy/apache-windows.conf`](deploy/apache-windows.conf).
4. Set `ADMIN_TOKEN`, and set `CORS_ORIGINS` to the dashboard's real origin.

TikTok webhooks need a publicly trusted certificate, so they need a real domain, not a bare IP. The notes are in the Caddyfile.

### Windows Server with Apache 2.4

Build and copy the frontend to Apache's document root with one command:

```powershell
Push-Location frontend
npm.cmd run deploy:apache
Pop-Location
```

The command builds the frontend, then copies `dist` to `C:\Apache24\htdocs\myapp`. To use a different Apache document root, pass it after `--`, for example `npm.cmd run deploy:apache -- -Destination 'D:\Apache24\htdocs\myapp'`.

The [Apache configuration snippet](deploy/apache-windows.conf) serves the static frontend from `C:\Apache24\htdocs\myapp` and proxies `/api/*`, `/login`, and `/callback` to the single FastAPI backend on `127.0.0.1:8000`. The frontend calls same-origin `/api/*` URLs. Port 5173 is Vite's development server; it is not used for production deployment. Do not use the legacy Flask callback app in `backend/authcalllback` for this dashboard.

Start the backend once from `backend`:

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Set `TIKTOK_REDIRECT_URI=https://dataset-asean.e-genie.ai/callback` and register that exact URL in TikTok Partner Center. Keep port 8000 private; Apache alone should accept public HTTPS traffic and present a trusted certificate valid for `dataset-asean.e-genie.ai`. For unattended operation, run the backend under a Windows service manager or Task Scheduler with the `backend` working directory and `.env`. In the existing Apache SSL virtual host, include `C:\path\to\repo\deploy\apache-windows.conf`. Keep the existing certificate directives and `<VirtualHost *:443>`. Ensure `mod_ssl`, `mod_proxy`, `mod_proxy_http`, and `mod_dir` are loaded.

Before editing Apache configuration, make a timestamped backup of every file you will change. For the common setup:

```powershell
$apache = 'C:\Apache24'
$backup = Join-Path $apache ('config-backups\apache-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $backup -Force | Out-Null
Copy-Item "$apache\conf\httpd.conf" $backup
Copy-Item "$apache\conf\extra\httpd-ssl.conf" $backup
```

After including the snippet, run the syntax test before restarting:

```powershell
& "$apache\bin\httpd.exe" -t
if ($LASTEXITCODE -eq 0) {
    Restart-Service -Name 'Apache.2.4'
} else {
    throw 'Apache config test failed; service was not restarted.'
}
```

Verify on the server that `http://127.0.0.1:8000/api/health` returns `ok: true` and `http://127.0.0.1:8000/callback` returns the expected missing-code page, then check `https://<your-host>/` and `https://<your-host>/api/health` externally.

## Troubleshooting

- **Dashboard shows 401 / asks to sign in again.** Your session token expired or was signed out, or doesn't match `ADMIN_TOKEN`. Sign in again via the auth window. Restart the backend after changing `.env`.
- **Dashboard is empty.** No shop is connected yet. Run `seed_demo` or `connect_shop status`.
- **`FERNET_KEY` errors when connecting a shop.** The key is missing or invalid. Generate a new one with the command in step 1.
- **CORS errors when the frontend runs on another origin.** Add that origin to `CORS_ORIGINS`. Separate multiple origins with commas.
