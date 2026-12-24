"""Connect a TikTok Shop seller account from the command line (see docs/02-tiktok-setup.md).

    python -m scripts.connect_shop serve               # optional standalone callback server; app.main includes callback routes
    python -m scripts.connect_shop url                 # print the seller authorization link
    python -m scripts.connect_shop exchange [CODE|URL] # exchange code -> tokens, discover shops, backfill
    python -m scripts.connect_shop import-tokens [tokens.json]  # import output of the original Flask app.py
    python -m scripts.connect_shop status              # accounts / shops / token expiry
    python -m scripts.connect_shop refresh             # force-refresh all access tokens
    python -m scripts.connect_shop sync                # incremental order + analytics sync now
    python -m scripts.connect_shop backfill --days 60  # re-pull order history
"""

import argparse
import asyncio
import json
import logging
import sys
from urllib.parse import urlparse

from sqlalchemy import select

from app import db
from app.config import settings
from app.models import SellerAccount, Shop
from app.services import auth_flow, context, sync, tokens


def _print_shops(shops: list[Shop]) -> None:
    for s in shops:
        print(f"  - shop #{s.id}  {s.name}  [{s.region}]  shop_id={s.shop_id}  {s.currency} {s.timezone}")


async def cmd_url(_: argparse.Namespace) -> None:
    url, state = auth_flow.build_authorize_url()
    print("\n1) Open this link while logged in to the seller's TikTok Shop account and click Authorize:\n")
    print(f"   {url}\n")
    print(f"   (state = {state})")
    print("\n2) You'll land on your redirect URL with ?code=... in the address bar (the page may not load - fine).")
    print("3) Immediately run:  python -m scripts.connect_shop exchange <code or whole URL>\n")


async def _after_connect(session, account: SellerAccount, shops: list[Shop], args: argparse.Namespace) -> None:
    print(f"\nConnected seller '{account.seller_name}' (open_id={account.open_id}, region={account.base_region})")
    print(f"Access token valid until {account.access_expires_at}")
    print(f"Shops ({len(shops)}):")
    _print_shops(shops)
    if args.no_backfill:
        return
    for shop in shops:
        print(f"\nBackfilling {args.days} days of orders for {shop.name} ...")
        n = await sync.backfill_shop(session, shop, args.days)
        print(f"  {n} orders stored")
        try:
            k = await sync.sync_analytics_shop(session, shop)
            print(f"  {k} days of official analytics stored")
        except Exception as exc:  # noqa: BLE001
            print(f"  analytics sync skipped: {exc}")
    print("\nDone. Start the API (uvicorn app.main:app) and open the dashboard.")


async def cmd_exchange(args: argparse.Namespace) -> None:
    code = args.code or input("Paste the auth code (or the full redirect URL): ").strip()
    if not code:
        sys.exit("no code given")
    async with db.SessionLocal() as session:
        account, shops = await auth_flow.connect_with_code(session, code)
        await _after_connect(session, account, shops, args)


async def cmd_import_tokens(args: argparse.Namespace) -> None:
    """Import tokens.json written by the original Flask auth script (app.py)."""
    with open(args.path, encoding="utf-8") as f:
        payload = json.load(f)
    async with db.SessionLocal() as session:
        account, shops = await auth_flow.connect_with_token_payload(session, payload)
        await _after_connect(session, account, shops, args)
    print(f"Tip: {args.path} holds plaintext tokens - delete it now that they are stored encrypted.")


async def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    from app.auth_server import build_app

    public_port, path = auth_flow.callback_bind()
    redirect = urlparse(settings.tiktok_redirect_uri or f"http://localhost:{public_port}{path}")
    ssl_kwargs: dict = {}
    if args.ssl_certfile:
        # Serve HTTPS directly (needs permission to bind 443 on Linux: run as root or setcap).
        port = args.port or public_port
        ssl_kwargs = {"ssl_certfile": args.ssl_certfile, "ssl_keyfile": args.ssl_keyfile}
        mode = f"HTTPS directly on :{port}"
    elif redirect.scheme == "https":
        # Typical: nginx/Caddy terminates TLS on 443 and proxies to us.
        port = args.port or 8001
        mode = f"plain HTTP on :{port} - a TLS reverse proxy must forward {redirect.netloc}{path} to 127.0.0.1:{port}"
    else:
        port = args.port or public_port
        mode = f"plain HTTP on :{port}"

    print(f"\nCallback server: {mode}")
    print(f"Redirect URI (must match Partner Center): {redirect.geturl()}")
    print(f"Seller opens:  {redirect.scheme}://{redirect.netloc}/login\n")
    server = uvicorn.Server(
        uvicorn.Config(build_app(), host=args.host, port=port, log_level="info",
                       proxy_headers=True, forwarded_allow_ips="127.0.0.1", **ssl_kwargs)
    )
    await server.serve()


async def cmd_status(_: argparse.Namespace) -> None:
    async with db.SessionLocal() as session:
        accounts = (await session.execute(select(SellerAccount))).scalars().all()
        if not accounts:
            print("No accounts connected yet. Run: python -m scripts.connect_shop url")
        for a in accounts:
            print(f"Account #{a.id} {a.seller_name} [{a.base_region}] status={a.status}")
            print(f"  access expires {a.access_expires_at}, refresh expires {a.refresh_expires_at}")
            if a.last_error:
                print(f"  last error: {a.last_error}")
            _print_shops(a.shops)
            for s in a.shops:
                print(f"    shop #{s.id} last order sync {s.last_order_sync_at}, analytics {s.last_analytics_sync_at}")


async def cmd_refresh(_: argparse.Namespace) -> None:
    async with db.SessionLocal() as session:
        for a in (await session.execute(select(SellerAccount))).scalars().all():
            await tokens.refresh_account(session, a)
            print(f"Account #{a.id} refreshed; expires {a.access_expires_at}")


async def cmd_sync(_: argparse.Namespace) -> None:
    await sync.run_order_sync_all()
    await sync.run_analytics_sync_all()
    print("Sync finished (see sync_runs / GET /api/sync/status for details).")


async def cmd_backfill(args: argparse.Namespace) -> None:
    async with db.SessionLocal() as session:
        for shop in (await session.execute(select(Shop).where(Shop.is_active.is_(True)))).scalars().all():
            n = await sync.backfill_shop(session, shop, args.days)
            print(f"{shop.name}: {n} orders")


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="connect_shop", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("url").set_defaults(fn=cmd_url)
    ex = sub.add_parser("exchange")
    ex.add_argument("code", nargs="?")
    ex.add_argument("--days", type=int, default=30)
    ex.add_argument("--no-backfill", action="store_true")
    ex.set_defaults(fn=cmd_exchange)
    sv = sub.add_parser("serve", help="run only the OAuth callback server (standalone; normally use app.main)")
    sv.add_argument("--host", default="0.0.0.0")
    sv.add_argument("--port", type=int, default=None, help="local port (default: 8080 behind a TLS proxy for https redirects)")
    sv.add_argument("--ssl-certfile", default=None, help="serve HTTPS directly with this certificate")
    sv.add_argument("--ssl-keyfile", default=None)
    sv.set_defaults(fn=cmd_serve)
    it = sub.add_parser("import-tokens", help="import tokens.json from the original Flask script")
    it.add_argument("path", nargs="?", default="tokens.json")
    it.add_argument("--days", type=int, default=30)
    it.add_argument("--no-backfill", action="store_true")
    it.set_defaults(fn=cmd_import_tokens)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("refresh").set_defaults(fn=cmd_refresh)
    sub.add_parser("sync").set_defaults(fn=cmd_sync)
    bf = sub.add_parser("backfill")
    bf.add_argument("--days", type=int, default=30)
    bf.set_defaults(fn=cmd_backfill)
    args = p.parse_args()
    try:
        await args.fn(args)
    finally:
        await context.close()
        await db.engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
