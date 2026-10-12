"""SSO connectivity check: hidden prompts or private local file, no orders."""
import argparse
import getpass
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlencode, urlsplit

import requests


def session_payload(app_id, auth, secret):
    return {"applicationId": app_id, "token": auth,
            "checksum": hashlib.sha256((app_id + auth + secret).encode()).hexdigest()}


def parse_auth(callback):
    parsed = urlsplit(callback)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1"
            or parsed.port != 8766 or parsed.path != "/callback"):
        raise ValueError("Expected the configured localhost callback URL")
    tokens = parse_qs(parsed.query).get("auth", [])
    if len(tokens) != 1 or not tokens[0]:
        raise ValueError("Callback must contain exactly one auth parameter")
    return tokens[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--credentials-file', type=Path)
    args = parser.parse_args()
    if args.credentials_file:
        if args.credentials_file.stat().st_mode & 0o077:
            raise ValueError('Credential file must have owner-only permissions')
        settings = json.loads(args.credentials_file.read_text())
        app_id = settings['application_id'].strip()
        secret = settings['api_secret'].strip()
        callback = settings['callback_url'].strip()
        if not app_id or not secret or not callback:
            raise ValueError('Fill application_id, api_secret and callback_url in the local file')
    elif not sys.stdin.isatty():
        raise RuntimeError("Run interactively in Terminal; credentials must not be echoed")
    else:
        app_id = input("Application ID [dev_Zh8UGNrE]: ").strip() or "dev_Zh8UGNrE"
        print("Set the application's Redirect URL to http://127.0.0.1:8766/callback")
        print("No callback server is running: copy the final address after browser login,")
        print("even if the browser says connection refused. Do not share that address.")
        secret = getpass.getpass("API key/secret (hidden): ").strip()
        print("Open: https://flow.rupeezy.in?" + urlencode({"applicationId": app_id}))
        callback = getpass.getpass("Final callback URL (hidden): ").strip()
    if not secret:
        raise ValueError("API key is required")
    auth = parse_auth(callback)
    try:
        response = requests.post("https://vortex-api.rupeezy.in/v2/user/session",
                                 headers={"x-api-key": secret},
                                 json=session_payload(app_id, auth, secret),
                                 timeout=30, allow_redirects=False)
        data = response.json()
    except (requests.RequestException, ValueError):
        raise RuntimeError("Session exchange failed; no credentials were logged") from None
    if response.status_code != 200 or data.get("status") != "success":
        raise RuntimeError("Session rejected; check application settings and account approval")
    account = data.get("data", {})
    if not account.get("access_token"):
        raise RuntimeError("Session response did not contain an access token")
    if account.get("user_id") != "AQ1411":
        raise RuntimeError("Unexpected account; refusing to continue")
    print("SSO authenticated for the expected account.")
    print("Trading active:", account.get("tradingActive", "not reported"))
    print("MTF reported:", "MTF" in account.get("product_types", []))
    print("No orders sent; access token not printed or persisted.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("Login cancelled") from None
    except Exception:
        raise SystemExit("Login check failed. Verify callback, credentials and approval; no orders sent.") from None
