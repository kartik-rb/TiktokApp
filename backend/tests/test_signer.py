import hashlib
import hmac

from app.tiktok.signer import build_sign_string, generate_sign
from app.tiktok.webhook import compute_signature, verify_signature

PATH = "/order/202309/orders/search"
PARAMS = {"timestamp": "1700000000", "app_key": "k", "sign": "ignored", "access_token": "ignored", "shop_cipher": "c", "page_size": "100"}
BODY = '{"create_time_ge":1}'


def test_sign_string_sorts_and_excludes():
    s = build_sign_string(PATH, PARAMS, BODY)
    assert s == PATH + "app_keykpage_size100shop_cipherctimestamp1700000000" + BODY


def test_multipart_body_not_signed():
    assert build_sign_string(PATH, PARAMS, BODY, "multipart/form-data; boundary=x").endswith("timestamp1700000000")


def test_generate_sign_is_wrapped_hmac_sha256():
    s = build_sign_string(PATH, PARAMS, BODY)
    expected = hmac.new(b"sec", ("sec" + s + "sec").encode(), hashlib.sha256).hexdigest()
    assert generate_sign(PATH, PARAMS, "sec", BODY) == expected


def test_fixed_vector():
    # Regression guard: change only if the documented algorithm changes.
    assert generate_sign("/authorization/202309/shops", {"app_key": "abc", "timestamp": "1700000000"}, "secret") == hmac.new(
        b"secret", b"secret/authorization/202309/shopsapp_keyabctimestamp1700000000secret", hashlib.sha256
    ).hexdigest()


def test_webhook_signature():
    body = b'{"type":1}'
    sig = compute_signature("k", "s", body)
    assert sig == hmac.new(b"s", b"k" + body, hashlib.sha256).hexdigest()
    assert verify_signature("k", "s", body, sig)
    assert not verify_signature("k", "s", body, "deadbeef")
    assert not verify_signature("k", "s", body, None)
