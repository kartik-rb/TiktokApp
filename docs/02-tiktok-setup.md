# 02 — TikTok Partner Center setup & connecting a shop

## 1. Partner Center app (already reviewed)
In **Partner Center → App & Service → your app** (global Partner Center for SEA: `partner.tiktokshop.com`):

1. **Basic information**: note the **App Key** and **App Secret**, and copy the **authorization link** (`https://services.tiktokshop.com/open/authorize?service_id=…`).
2. **Redirect URL**: currently `http://<server-ip>:8080/callback`. That is a server we control, and the callback server (section 3A) must be running there while a seller authorizes.
3. **API scopes**: the app must have these packages approved:
   - Authorization: *Get Authorized Shops*
   - Order: *Get Order List*, *Get Order Detail*
   - Data / Analytics: *Get Shop Performance*. This is optional, and the official daily GMV is skipped without it.
   - Seller / Shop info
4. **Webhook (optional, for second-level updates)**: subscribe to **Order Status Change** and point it at `https://<public-host>/api/webhooks/tiktok`. See section 4.

## 2. Configure `.env`
Copy `.env.example` to `.env` at the repo root and fill in the following:

```
TIKTOK_APP_KEY=...
TIKTOK_APP_SECRET=...
TIKTOK_AUTH_URL=https://services.tiktokshop.com/open/authorize?service_id=...
TIKTOK_REDIRECT_URI=http://<server-ip>:8080/callback
FERNET_KEY=...          # generate: python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"
ADMIN_TOKEN=...         # any long random string; the dashboard asks for it
```

The short names from the original Flask script (`APP_KEY`, `APP_SECRET`, `AUTH_URL`, `REDIRECT_URI`) are accepted too.

## 3. Connect the shop

### A. Callback server (recommended)
This replaces the original Flask `app.py` and keeps the same routes (`/`, `/login`, `/callback` on port 8080). The code is exchanged the moment TikTok redirects, so it cannot expire. Tokens go **encrypted into the database** instead of a plaintext `tokens.json`. Shops are discovered, and 30 days of orders are backfilled automatically.

Run it **on the machine the Redirect URL points to**, with the project and the same `.env` and `DATABASE_URL` as the dashboard backend.

The redirect URL is now `https://56.68.12.81/callback`, which is HTTPS on port 443. TLS is terminated by a reverse proxy, and the callback server listens on `127.0.0.1:8080` behind it:

```bash
# on the server
cd backend
python -m scripts.connect_shop serve                       # https redirect -> listens on :8080 behind the proxy
PUBLIC_HOST=56.68.12.81 caddy run --config ../deploy/Caddyfile   # or use deploy/nginx.conf
```

The proxy routes `/login` and `/callback` to the callback server (:8080), and `/api/*` to the dashboard API (:8000, which includes webhooks). Open port 443 in the server firewall or security group.

To skip the proxy, you can serve HTTPS directly. Binding port 443 needs root or `setcap`:
```bash
python -m scripts.connect_shop serve --ssl-certfile cert.pem --ssl-keyfile key.pem   # binds :443
```

**Certificate on a bare IP:** without a domain, the certificate is self-signed (`tls internal` in Caddy, or the `openssl` command in `deploy/nginx.conf`). The seller's browser shows a warning once when TikTok redirects to `/callback`. Click through it and the code is still delivered. TikTok **webhooks** do need a publicly trusted certificate, so point a domain at the server before enabling them.

Then the seller opens `https://56.68.12.81/login`, which redirects to TikTok. They click **Authorize** and land on `/callback`, which shows "Authorization complete" and lists the connected shops.

> The callback server and the API must share one database. Run both on the server and point `DATABASE_URL` at the same Postgres. With SQLite, use the same `backend/tiktok.db` file.

### B. Already have a `tokens.json` from the old Flask script
```bash
python -m scripts.connect_shop import-tokens path/to/tokens.json
```
This stores the tokens encrypted, discovers shops, and backfills orders. Delete the plaintext `tokens.json` afterwards.

### C. Manual copy-paste (fallback)
```bash
python -m scripts.connect_shop url               # prints the authorization link
# authorize, then copy ?code=... from the address bar of the redirect page
python -m scripts.connect_shop exchange "<code or full redirect URL>"   # run IMMEDIATELY - codes expire in minutes
```
This only works if nothing else (such as the old Flask app) consumed the code first.

Other commands:

```bash
python -m scripts.connect_shop status      # accounts, shops, token expiry
python -m scripts.connect_shop refresh     # force a token refresh
python -m scripts.connect_shop sync        # run an order + analytics sync now
python -m scripts.connect_shop backfill --days 60
```

### Getting a fresh code
A code can be used once and expires within minutes. If the exchange fails with an invalid or expired code, simply open `/login` again (flow A), or run `url` again and exchange the new code at once (flow C). Re-authorizing an already connected seller updates the same account row, keyed by `open_id`.

### Token lifecycle
After connecting, the backend refreshes the access token automatically whenever it is less than 24h from expiry. It also refreshes once on an "expired token" API error. If the refresh token itself expires (months later) or the seller revokes access, the account shows `status = reauth_required` and you repeat section 3.

## 4. Webhooks in local development (optional)
TikTok must reach the backend over public HTTPS:

```bash
cloudflared tunnel --url http://localhost:8000     # or: ngrok http 8000
```

Set the webhook URL in Partner Center to `https://<tunnel-host>/api/webhooks/tiktok`. Every webhook is verified with an HMAC-SHA256 signature using the App Secret, and unsigned or forged calls are rejected with 401. Without webhooks, the 2-minute polling still keeps GMV current.
