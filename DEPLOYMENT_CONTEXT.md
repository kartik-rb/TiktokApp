# Deployment context

Last updated: 23 December 2026

## Goal
Run a full-stack app on the same server as the TikTok Shop OAuth service, public over HTTPS through Apache on port 443.

## Environment
- Windows Server on AWS EC2
- Apache 2.4 at `C:\Apache24`, service name `Apache.2.4`
- TikTok auth project at `Downloads\tiktok_auth` (Python, `.venv`, `.env`), run from Git Bash
- App frameworks and domain: **not yet specified**

## Done (confirmed)
- SSL certificate configured in `C:\Apache24\conf\extra\httpd-ssl.conf`
  - `conf/ssl/server.crt`, `conf/ssl/server.key`, `conf/ssl/gb_bundle.txt`
  - Backup: `httpd-ssl.conf.bak2`
- `httpd.exe -t` returned `Syntax OK`; Apache restarted and was running
- `SSLCertificateFile` and `SSLCertificateKeyFile` each appear three times (duplicates can be removed)

## Provided but not yet verified
- Updated `app.py`: runs on `127.0.0.1:5000` without SSL, uses absolute paths, saves tokens only when TikTok returns `code == 0`
- Enabling `mod_proxy` and `mod_proxy_http` in `httpd.conf`
- Proxying `/` to `127.0.0.1:5000` in the SSL virtual host

## Issue seen
Running `python app.py` failed with "An attempt was made to access a socket in a way forbidden by its access permissions". Likely cause: the old script used port 443, which Apache needs. Not yet confirmed fixed.

## Target layout (to do)
| Public path | Served by |
|---|---|
| `/` | Front-end build in `C:/Apache24/htdocs/myapp` |
| `/api/...` | App backend on `127.0.0.1:5000` |
| `/login`, `/callback` | TikTok Flask app on `127.0.0.1:8001` |

Inside the `<VirtualHost>`, replacing the earlier `ProxyPass` lines:

```apache
DocumentRoot "C:/Apache24/htdocs/myapp"
<Directory "C:/Apache24/htdocs/myapp">
    Require all granted
    FallbackResource /index.html
</Directory>

ProxyPreserveHost On
ProxyPass /api http://127.0.0.1:5000/api
ProxyPassReverse /api http://127.0.0.1:5000/api
ProxyPass /login http://127.0.0.1:8001/login
ProxyPass /callback http://127.0.0.1:8001/callback
```

## Next steps
1. Change the TikTok `app.py` port to `8001`.
2. Build the front end and copy the output to `htdocs/myapp`.
3. Call the backend from the front end as `/api/...`, not `localhost`.
4. Apply the Apache config, run `httpd.exe -t`, restart Apache.
5. Set the TikTok redirect URL to `https://<domain>/callback` and test `/login`.
6. Run services persistently (Waitress for Flask on Windows).

## Assumptions to check
- Backend routes start with `/api`.
- The app has no `/login` or `/callback` routes of its own.
- The front end is a static single-page app. If server-rendered (e.g. Next.js), proxy `/` to its port instead.

## Rules for changes
- Back up config files before editing.
- Run `C:\Apache24\bin\httpd.exe -t` before restarting.
- Keep ports 5000 and 8001 closed to the internet.
- Never commit `.env`, `tokens.json` or private keys; add them to `.gitignore`.
