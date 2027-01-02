"""Lichess OAuth2 PKCE authentication helpers.

Implements RFC 7636 PKCE with S256 challenge for one-click "Login with Lichess"
without requiring manual API tokens from end users.
Default scopes: board:play challenge:write
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from typing import Any
from urllib.parse import urlencode

import requests

LICHESS_AUTH_URL = "https://lichess.org/oauth"
LICHESS_TOKEN_URL = "https://lichess.org/api/token"
LICHESS_ACCOUNT_URL = "https://lichess.org/api/account"
DEFAULT_SCOPES = "board:play challenge:write"


def generate_pkce_pair() -> tuple[str, str]:
    """Return a cryptographically secure (code_verifier, code_challenge) pair."""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode("ascii")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def generate_state() -> str:
    """Return a random CSRF state string for OAuth2."""
    return secrets.token_urlsafe(32)


def build_authorization_url(
    client_id: str,
    redirect_uri: str,
    code_challenge: str,
    state: str,
    scope: str = DEFAULT_SCOPES,
    username_hint: str | None = None,
) -> str:
    """Build the Lichess OAuth2 authorization URL."""
    params: dict[str, str] = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": scope,
        "code_challenge_method": "S256",
        "code_challenge": code_challenge,
        "state": state,
    }
    if username_hint:
        params["username"] = username_hint
    return f"{LICHESS_AUTH_URL}?{urlencode(params)}"


def exchange_code_for_token(
    client_id: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    timeout: int = 15,
) -> dict[str, Any]:
    """Exchange an authorization code for a Lichess OAuth2 bearer access token."""
    payload = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": code_verifier,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
    }
    resp = requests.post(
        LICHESS_TOKEN_URL,
        data=payload,
        headers={"Accept": "application/json", "User-Agent": "ChessCoachAI/1.0 (+https://chesscoach-drama.duckdns.org)"},
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()


def revoke_token(access_token: str, timeout: int = 10) -> bool:
    """Best-effort revocation of a Lichess OAuth2 bearer token."""
    try:
        resp = requests.delete(
            LICHESS_TOKEN_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "User-Agent": "ChessCoachAI/1.0 (+https://chesscoach-drama.duckdns.org)",
            },
            timeout=timeout,
        )
        return resp.status_code in (200, 204)
    except requests.RequestException:
        return False


def fetch_account_profile(access_token: str, timeout: int = 15) -> dict[str, Any]:
    """Fetch the authenticated Lichess user's profile."""
    resp = requests.get(
        LICHESS_ACCOUNT_URL,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
            "User-Agent": "ChessCoachAI/1.0 (+https://chesscoach-drama.duckdns.org)",
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()
