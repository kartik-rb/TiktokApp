# 02 — TikTok Partner Center setup & connecting a shop

## 1. Partner Center app (already reviewed)
In **Partner Center → App & Service → your app** (global Partner Center for SEA: `partner.tiktokshop.com`):

1. **Basic information**: note the **App Key** and **App Secret**, and copy the **authorization link** (`https://services.tiktokshop.com/open/authorize?service_id=…`).
2. **Redirect URL**: `https://dataset-asean.e-genie.ai/callback`. This URL must be routed by the production TLS proxy to this repository's FastAPI callback service.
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
TIKTOK_REDIRECT_URI=https://dataset-asean.e-genie.ai/callback
FERNET_KEY=...          # generate: python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"
ADMIN_TOKEN=...         # any long random string; the dashboard asks for it
```

The short names from the original Flask script (`APP_KEY`, `APP_SECRET`, `AUTH_URL`, `REDIRECT_URI`) are accepted too.

## 3. Connect the shop

### A. Callback routes in the backend (recommended)
This replaces the original Flask `app.py` in `backend/authcalllback`. The dashboard backend serves `/login` and `/callback` in the same process as `/api/*`; there is no separate callback process to start. The code is exchanged the moment TikTok redirects, so it cannot expire. Tokens go **encrypted into the database** instead of a plaintext `tokens.json`. Shops are discovered, and 30 days of orders are backfilled automatically.

Run the dashboard backend on the machine the Redirect URL points to, with the project `.env` and database configured.

The redirect URL is `https://dataset-asean.e-genie.ai/callback`, which is HTTPS on port 443. TLS is terminated by a reverse proxy, which forwards API and callback requests to the same backend on `127.0.0.1:8000`:

```powershell
# On Windows Server, start from the backend folder:
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Configure the TLS proxy for `dataset-asean.e-genie.ai` with a publicly trusted certificate. It routes `/login`, `/callback`, and `/api/*` to `127.0.0.1:8000`. Only the proxy should be publicly reachable on port 443; keep port 8000 private.

In **Partner Center**, register the exact redirect URL `https://dataset-asean.e-genie.ai/callback`. In the dashboard, **Accounts & sync → Connect account** opens TikTok in a pop-up; after authorization, the callback stores the account, closes the pop-up, and refreshes the dashboard. There is no need to copy the callback URL or code.

> OAuth callbacks and the API now run in one process, so they use the same configured database automatically.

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
