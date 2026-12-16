import httpx
from sqlalchemy import select

from app.main import app
from app.models import User, UserSession
from app.services import auth as auth_service


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_register_login_me_logout_flow(session, shop):
    async with client() as c:
        status = await c.get("/api/auth/status")
        assert status.status_code == 200
        assert status.json()["has_users"] is False
        assert status.json()["registration_open"] is True

        # Register first user
        reg = await c.post(
            "/api/auth/register",
            json={"email": "Alice@Example.com", "password": "strongpassword", "name": "Alice"},
        )
        assert reg.status_code == 201, reg.text
        data = reg.json()
        token = data["token"]
        assert data["user"]["email"] == "alice@example.com"
        assert data["user"]["name"] == "Alice"

        # Password is hashed, raw session token is not stored
        user_row = (await session.execute(select(User))).scalars().one()
        assert user_row.password_hash != "strongpassword"
        assert user_row.password_hash.startswith("scrypt$")
        sess_row = (await session.execute(select(UserSession))).scalars().one()
        assert sess_row.token_hash != token
        assert sess_row.token_hash == auth_service.hash_token(token)

        # Registration is locked once the first account exists (even for a different email)
        dup = await c.post("/api/auth/register", json={"email": "attacker@example.com", "password": "otherpassword"})
        assert dup.status_code == 403

        # Status now reports has_users = True and registration_open = False
        st = (await c.get("/api/auth/status")).json()
        assert st["has_users"] is True
        assert st["registration_open"] is False

        # Protected endpoints now require auth
        assert (await c.get("/api/shops")).status_code == 401
        assert (await c.get("/api/auth/me")).status_code == 401

        # Valid bearer token works for /api/auth/me and protected routes
        headers = {"Authorization": f"Bearer {token}"}
        me = await c.get("/api/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "alice@example.com"
        assert (await c.get("/api/shops", headers=headers)).status_code == 200

        # Login with wrong password fails
        bad = await c.post("/api/auth/login", json={"email": "alice@example.com", "password": "wrong"})
        assert bad.status_code == 401

        # Login with right password issues a new token
        login = await c.post("/api/auth/login", json={"email": "alice@example.com", "password": "strongpassword"})
        assert login.status_code == 200
        token2 = login.json()["token"]
        assert token2 != token

        # Logout revokes token in SQLite
        out = await c.post("/api/auth/logout", headers=headers)
        assert out.status_code == 200
        assert (await c.get("/api/auth/me", headers=headers)).status_code == 401
        # Other active session still works
        assert (await c.get("/api/auth/me", headers={"Authorization": f"Bearer {token2}"})).status_code == 200


async def test_auth_validation(session):
    async with client() as c:
        r1 = await c.post("/api/auth/register", json={"email": "not-an-email", "password": "strongpassword"})
        assert r1.status_code == 422
        r2 = await c.post("/api/auth/register", json={"email": "bob@example.com", "password": "123"})
        assert r2.status_code == 422
