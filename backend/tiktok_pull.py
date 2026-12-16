"""
Read-only: prints the raw JSON TikTok returns for shops, orders and GMV (analytics).
Uses the token already stored (encrypted) in the project's tiktok.db. Never refreshes
or writes anything, so it cannot disturb the project's stored tokens.

Run from the backend folder:   python tiktok_raw.py
Needs:  pip install requests python-dotenv cryptography
"""
import os, sys, json, time, hmac, hashlib, sqlite3
from datetime import datetime, timezone
import requests
from dotenv import load_dotenv
from cryptography.fernet import Fernet

load_dotenv()
APP_KEY = os.getenv("TIKTOK_APP_KEY") or os.getenv("APP_KEY")
APP_SECRET = os.getenv("TIKTOK_APP_SECRET") or os.getenv("APP_SECRET")
FERNET_KEY = os.getenv("FERNET_KEY")
ANALYTICS_VER = os.getenv("TIKTOK_ANALYTICS_VERSION", "202405")
DB_PATH = os.getenv("DB_PATH", "tiktok.db")
API = "https://open-api.tiktokglobalshop.com"

if not (APP_KEY and APP_SECRET and FERNET_KEY):
    sys.exit("Missing TIKTOK_APP_KEY / TIKTOK_APP_SECRET / FERNET_KEY in .env")

con = sqlite3.connect(DB_PATH)
row = con.execute(
    "SELECT access_token_enc, access_expires_at, status FROM seller_accounts ORDER BY id DESC LIMIT 1"
).fetchone()
if not row:
    sys.exit("No seller account in tiktok.db. Authorize first via /login.")
TOKEN = Fernet(FERNET_KEY.encode()).decrypt(row[0].encode()).decode()
print(f"Account status: {row[2]} | access token expires: {row[1]}")

shop = con.execute("SELECT cipher, name, region FROM shops ORDER BY id LIMIT 1").fetchone()
cipher = shop[0] if shop else None
if shop:
    print(f"Shop in DB: {shop[1]} ({shop[2]})")


def call(method, path, params=None, body=None):
    p = dict(params or {})
    p["app_key"] = APP_KEY
    p["timestamp"] = str(int(time.time()))
    body_str = json.dumps(body, separators=(",", ":")) if body is not None else ""
    joined = "".join(f"{k}{p[k]}" for k in sorted(p) if k not in ("sign", "access_token"))
    p["sign"] = hmac.new(APP_SECRET.encode(),
                         (APP_SECRET + path + joined + body_str + APP_SECRET).encode(),
                         hashlib.sha256).hexdigest()
    r = requests.request(method, API + path, params=p, data=body_str or None, timeout=60,
                         headers={"x-tts-access-token": TOKEN, "Content-Type": "application/json"})
    return r.json()


def show(title, res):
    print(f"\n{'=' * 20} {title} {'=' * 20}")
    print(json.dumps(res, indent=2, ensure_ascii=False))


shops = call("GET", "/authorization/202309/shops")
show("SHOPS", shops)
live = (shops.get("data") or {}).get("shops") or []
if not live:
    sys.exit("\nTikTok returned NO shops for this token. The token is not authorized for any shop "
             "(or it is stale). Re-authorize via /login, then run again.")
live_cipher = live[0]["cipher"]
if cipher and cipher != live_cipher:
    print("\nNOTE: the shop cipher stored in tiktok.db differs from the live one. Using the live one.")
cipher = live_cipher

now = int(time.time())
show("ORDERS (last 7 days, first 5)", call(
    "POST", "/order/202309/orders/search",
    params={"shop_cipher": cipher, "page_size": 5},
    body={"create_time_ge": now - 7 * 86400, "create_time_lt": now}))

show("GMV / SHOP PERFORMANCE (last 7 days)", call(
    "GET", f"/analytics/{ANALYTICS_VER}/shop/performance",
    params={"shop_cipher": cipher,
            "start_date_ge": datetime.fromtimestamp(now - 7 * 86400, timezone.utc).strftime("%Y-%m-%d"),
            "end_date_lt": datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d"),
            "granularity": "1D", "currency": "LOCAL"}))  