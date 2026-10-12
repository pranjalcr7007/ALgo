import hashlib
import pytest
from scripts.rupeezy_login import parse_auth, session_payload


def test_checksum():
    assert session_payload("app", "auth", "secret")["checksum"] == hashlib.sha256(
        b"appauthsecret").hexdigest()


def test_callback():
    assert parse_auth("http://127.0.0.1:8766/callback?auth=abc") == "abc"
    for url in ["https://evil.test/?auth=abc", "http://127.0.0.1:8766/callback",
                "http://127.0.0.1:8766/callback?auth=a&auth=b"]:
        with pytest.raises(ValueError):
            parse_auth(url)
