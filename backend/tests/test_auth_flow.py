import time

import httpx
from sqlalchemy import select

from app.models import SellerAccount, Shop
from app.services import auth_flow, tokens
from tests.conftest import API, AUTH, tt_ok


def token_payload(access="acc_new", refresh="ref_new"):
    now = int(time.time())
    return tt_ok(
        {
            "access_token": access,
            "access_token_expire_in": now + 7 * 86400,
            "refresh_token": refresh,
            "refresh_token_expire_in": now + 60 * 86400,
            "open_id": "open_xyz",
            "seller_name": "Seller ID",
            "seller_base_region": "ID",
            "granted_scopes": ["seller.order.info"],
        }
    )


def test_authorize_url_and_extract_code():
    url, state = auth_flow.build_authorize_url("st")
    assert url == "https://services.tiktokshop.com/open/authorize?service_id=1234&state=st"
    assert auth_flow.extract_code("https://example.com/cb?code=ABC123&state=st") == "ABC123"
    assert auth_flow.extract_code("  ABC123 ") == "ABC123"


async def test_connect_with_code(session, tt):
    token_route = tt.get(f"{AUTH}/api/v2/token/get").mock(return_value=httpx.Response(200, json=token_payload()))
    tt.get(f"{API}/authorization/202309/shops").mock(
        return_value=httpx.Response(
            200, json=tt_ok({"shops": [{"id": "7001", "name": "My ID Shop", "region": "ID", "cipher": "ROW_x", "code": "IDLC"}]})
        )
    )
    account, shops = await auth_flow.connect_with_code(session, "https://cb.example/?code=THECODE&state=1")
    assert dict(token_route.calls.last.request.url.params)["auth_code"] == "THECODE"
    assert account.open_id == "open_xyz" and tokens.decrypt(account.access_token_enc) == "acc_new"
    assert account.access_token_enc != "acc_new"  # encrypted at rest
    assert [(s.shop_id, s.currency, s.timezone, s.cipher) for s in shops] == [("7001", "IDR", "Asia/Jakarta", "ROW_x")]

    # Re-authorizing the same seller updates rather than duplicates.
    tt.get(f"{AUTH}/api/v2/token/get").mock(return_value=httpx.Response(200, json=token_payload("acc_2")))
    await auth_flow.connect_with_code(session, "CODE2")
    accounts = (await session.execute(select(SellerAccount))).scalars().all()
    assert len(accounts) == 1 and tokens.decrypt(accounts[0].access_token_enc) == "acc_2"
    assert len((await session.execute(select(Shop))).scalars().all()) == 1
