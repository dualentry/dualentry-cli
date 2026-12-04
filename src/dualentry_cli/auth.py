"""Authentication for DualEntry CLI - OAuth 2.1 with PKCE (RFC 7636) and a loopback redirect (RFC 8252)."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import secrets
import time
import webbrowser
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import keyring
import typer

from dualentry_cli import USER_AGENT
from dualentry_cli.client import APIError

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

CLIENT_ID = "dualentry-cli"
# The DualEntry OAuth server has the issuer `{api_url}/auth/oauth`. RFC 8414 §3.1 puts its metadata at
# `/.well-known/oauth-authorization-server/auth/oauth`; the bare well-known path is tried second.
_ISSUER_PATH = "/auth/oauth"
_WELL_KNOWN_PATH = "/.well-known/oauth-authorization-server"
# RFC 8707 resource of the public API: the token is good for `/public/*` only.
_RESOURCE_PATH = "/public"

_SERVICE_NAME = "dualentry-cli"
_KEY_NAME_TOKENS = "oauth_tokens"
# Written by CLI versions before OAuth tokens. Still read, so an existing login keeps working until the next login.
_KEY_NAME_API_KEY = "api_key"

_TOKEN_FILE = Path.home() / ".dualentry" / "tokens.json"

_HTTP_TIMEOUT = 30.0
_LOGIN_TIMEOUT_SECONDS = 300
# Refresh this long before the access token expires, so a request never starts with a token about to end.
_REFRESH_MARGIN_SECONDS = 60


def _generate_pkce_pair() -> tuple[str, str]:
    """Generate PKCE code_verifier and code_challenge per RFC 7636."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


@dataclass(frozen=True)
class OAuthTokens:
    access_token: str
    refresh_token: str
    expires_at: float
    token_endpoint: str
    revocation_endpoint: str | None
    resource: str

    def expires_soon(self, now: float | None = None) -> bool:
        return (now if now is not None else time.time()) >= self.expires_at - _REFRESH_MARGIN_SECONDS

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> OAuthTokens | None:
        try:
            return cls(**json.loads(raw))
        except (TypeError, ValueError):
            return None

    def with_response(self, payload: dict[str, Any]) -> OAuthTokens:
        """Return the tokens of a token endpoint response. The server rotates the refresh token on each refresh."""
        return OAuthTokens(
            access_token=payload["access_token"],
            refresh_token=payload.get("refresh_token") or self.refresh_token,
            expires_at=time.time() + int(payload.get("expires_in", 0)),
            token_endpoint=self.token_endpoint,
            revocation_endpoint=self.revocation_endpoint,
            resource=self.resource,
        )


# -- Credential storage ------------------------------------------------


def _read_file() -> dict[str, Any]:
    if not _TOKEN_FILE.exists():
        return {}
    try:
        data = json.loads(_TOKEN_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_file(data: dict[str, Any]) -> None:
    _TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    # Create the file owner-only, so the secret is never readable by others, not even for a moment.
    fd = os.open(_TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(data))
    _TOKEN_FILE.chmod(0o600)


def store_tokens(tokens: OAuthTokens) -> None:
    """Store the OAuth tokens in the system keyring, or in an owner-only file when no keyring is available."""
    try:
        keyring.set_password(_SERVICE_NAME, _KEY_NAME_TOKENS, tokens.to_json())
    except Exception:
        data = _read_file()
        data[_KEY_NAME_TOKENS] = asdict(tokens)
        _write_file(data)


def load_tokens() -> OAuthTokens | None:
    """Load the stored OAuth tokens."""
    try:
        raw = keyring.get_password(_SERVICE_NAME, _KEY_NAME_TOKENS)
        if raw:
            return OAuthTokens.from_json(raw)
    except Exception:
        pass
    stored = _read_file().get(_KEY_NAME_TOKENS)
    return OAuthTokens.from_json(json.dumps(stored)) if isinstance(stored, dict) else None


def load_api_key() -> str | None:
    """Load an API key stored by a CLI version before OAuth tokens."""
    try:
        key = keyring.get_password(_SERVICE_NAME, _KEY_NAME_API_KEY)
        if key:
            return key
    except Exception:
        pass
    key = _read_file().get(_KEY_NAME_API_KEY)
    return key if isinstance(key, str) else None


def clear_credentials() -> None:
    """Clear all stored credentials: the OAuth tokens and a legacy API key."""
    for name in (_KEY_NAME_TOKENS, _KEY_NAME_API_KEY):
        with contextlib.suppress(Exception):
            keyring.delete_password(_SERVICE_NAME, name)
    if _TOKEN_FILE.exists():
        with contextlib.suppress(OSError):
            _TOKEN_FILE.unlink()


# -- Server metadata (RFC 8414) ----------------------------------------


def _well_known_url(issuer: str) -> str:
    """RFC 8414 §3.1: the well-known segment goes between the host and the path of the issuer."""
    parts = urlsplit(issuer)
    return f"{parts.scheme}://{parts.netloc}{_WELL_KNOWN_PATH}{parts.path.rstrip('/')}"


def _fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=1)


def _error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text.strip()
    if isinstance(payload, dict) and "error" in payload:
        description = payload.get("error_description")
        return f"{payload['error']}: {description}" if description else str(payload["error"])
    return str(payload)


def discover(api_url: str) -> dict[str, Any]:
    """Read the authorization server metadata. Accept only the issuer that the URL names (RFC 8414 §3.3)."""
    base = api_url.rstrip("/")
    for issuer in (f"{base}{_ISSUER_PATH}", base):
        try:
            response = httpx.get(_well_known_url(issuer), headers={"User-Agent": USER_AGENT}, timeout=_HTTP_TIMEOUT)
        except httpx.HTTPError as exc:
            raise _fail(f"Could not reach {base}: {exc}") from None
        if response.status_code == 404:
            continue
        if response.status_code != 200:
            raise _fail(f"Could not read the sign-in settings of {base} (HTTP {response.status_code}).")
        try:
            metadata = response.json()
        except ValueError:
            metadata = None
        if not isinstance(metadata, dict) or metadata.get("issuer") != issuer:
            # The bare path can belong to another authorization server on the same host.
            continue
        if "S256" not in metadata.get("code_challenge_methods_supported", []) or not metadata.get("authorization_endpoint") or not metadata.get("token_endpoint"):
            raise _fail(f"The sign-in server of {base} does not support the login of this CLI.")
        return metadata
    raise _fail(f"{base} does not offer OAuth login. Check the API URL, or set X_API_KEY.")


def build_authorization_url(metadata: dict[str, Any], *, redirect_uri: str, code_challenge: str, state: str, resource: str) -> str:
    query = urlencode(
        {
            "response_type": "code",
            "client_id": CLIENT_ID,
            "redirect_uri": redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state,
            "resource": resource,
        }
    )
    endpoint = metadata["authorization_endpoint"]
    return f"{endpoint}{'&' if '?' in endpoint else '?'}{query}"


# -- Token endpoint ----------------------------------------------------


def _post_form(url: str, data: dict[str, str]) -> httpx.Response:
    # RFC 6749 §3.2: the token and revocation endpoints take a form body.
    return httpx.post(url, data=data, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=_HTTP_TIMEOUT)


def _exchange_code(metadata: dict[str, Any], *, code: str, code_verifier: str, redirect_uri: str, resource: str) -> OAuthTokens:
    try:
        response = _post_form(
            metadata["token_endpoint"],
            {
                "grant_type": "authorization_code",
                "client_id": CLIENT_ID,
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": redirect_uri,
                "resource": resource,
            },
        )
    except httpx.HTTPError as exc:
        raise _fail(f"Token exchange failed: {exc}") from None
    if response.status_code != 200:
        raise _fail(f"Token exchange failed (HTTP {response.status_code}): {_error_detail(response)}")
    empty = OAuthTokens("", "", 0.0, metadata["token_endpoint"], metadata.get("revocation_endpoint"), resource)
    return empty.with_response(response.json())


def refresh_tokens(tokens: OAuthTokens) -> OAuthTokens:
    """Trade the refresh token for a new pair. A refused refresh means the login ended."""
    try:
        response = _post_form(
            tokens.token_endpoint,
            {"grant_type": "refresh_token", "client_id": CLIENT_ID, "refresh_token": tokens.refresh_token, "resource": tokens.resource},
        )
    except httpx.HTTPError as exc:
        raise APIError(503, f"Could not refresh the login: {exc}") from None
    if response.status_code in {400, 401}:
        raise APIError(401, "Your login has expired or was revoked. Run: dualentry auth login")
    if response.status_code != 200:
        raise APIError(response.status_code, f"Could not refresh the login (HTTP {response.status_code}): {_error_detail(response)}")
    return tokens.with_response(response.json())


def revoke_tokens(tokens: OAuthTokens) -> None:
    """RFC 7009: revoke the login on the server. The refresh token ends the whole grant, the access token with it."""
    if not tokens.revocation_endpoint:
        msg = "the server has no revocation endpoint"
        raise RuntimeError(msg)
    response = _post_form(tokens.revocation_endpoint, {"token": tokens.refresh_token, "token_type_hint": "refresh_token", "client_id": CLIENT_ID})
    if response.status_code != 200:
        msg = f"HTTP {response.status_code}: {_error_detail(response)}"
        raise RuntimeError(msg)


class OAuthBearerAuth(httpx.Auth):
    """Send `Authorization: Bearer`, refresh before the access token expires, and refresh and retry once on 401."""

    requires_request_body = True

    def __init__(self, tokens: OAuthTokens, on_refresh: Callable[[OAuthTokens], None] | None = None):
        self._tokens = tokens
        self._on_refresh = on_refresh

    @property
    def tokens(self) -> OAuthTokens:
        return self._tokens

    def _refresh(self) -> None:
        # Another CLI process may have refreshed already: its pair is newer, and our refresh token is spent.
        stored = load_tokens()
        if stored is not None and stored.refresh_token != self._tokens.refresh_token and not stored.expires_soon():
            self._tokens = stored
            return
        self._tokens = refresh_tokens(self._tokens)
        if self._on_refresh is not None:
            self._on_refresh(self._tokens)

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        if self._tokens.expires_soon():
            self._refresh()
        request.headers["Authorization"] = f"Bearer {self._tokens.access_token}"
        response = yield request
        if response.status_code == 401:
            self._refresh()
            request.headers["Authorization"] = f"Bearer {self._tokens.access_token}"
            yield request


# -- Local callback server ---------------------------------------------


_SUCCESS_PAGE = b"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DualEntry - Login Successful</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            color: #f8fafc;
        }
        .container {
            text-align: center;
            padding: 3rem;
            max-width: 420px;
        }
        .logo {
            font-size: 2.5rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            margin-bottom: 2rem;
            background: linear-gradient(135deg, #3b82f6 0%, #8b5cf6 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }
        .checkmark {
            width: 80px;
            height: 80px;
            margin: 0 auto 1.5rem;
            background: linear-gradient(135deg, #10b981 0%, #059669 100%);
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            animation: scale-in 0.3s ease-out;
        }
        .checkmark svg { width: 40px; height: 40px; stroke: white; }
        @keyframes scale-in {
            0% { transform: scale(0); opacity: 0; }
            100% { transform: scale(1); opacity: 1; }
        }
        h1 {
            font-size: 1.5rem;
            font-weight: 600;
            margin-bottom: 0.75rem;
            color: #f1f5f9;
        }
        p {
            color: #94a3b8;
            font-size: 0.95rem;
            line-height: 1.6;
        }
        .hint {
            margin-top: 2rem;
            padding: 1rem;
            background: rgba(59, 130, 246, 0.1);
            border: 1px solid rgba(59, 130, 246, 0.2);
            border-radius: 8px;
            font-size: 0.85rem;
            color: #93c5fd;
        }
        code {
            background: rgba(0, 0, 0, 0.3);
            padding: 0.2rem 0.5rem;
            border-radius: 4px;
            font-family: 'SF Mono', Monaco, 'Cascadia Code', monospace;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="logo">DualEntry</div>
        <div class="checkmark">
            <svg fill="none" viewBox="0 0 24 24" stroke-width="3" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7" />
            </svg>
        </div>
        <h1>Authentication Successful</h1>
        <p>You're all set. You can close this window and return to your terminal.</p>
        <div class="hint">Your CLI is now ready. Try <code>dualentry auth status</code> to verify.</div>
    </div>
</body>
</html>"""

_FAILURE_PAGE = b"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>DualEntry - Login Failed</title></head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #0f172a; color: #f8fafc; text-align: center; padding: 4rem;">
    <h1>Login failed</h1>
    <p>Return to your terminal to see why, then run <code>dualentry auth login</code> again.</p>
</body>
</html>"""


class _CallbackServer(HTTPServer):
    result: dict[str, str] | None = None


class _CallbackHandler(BaseHTTPRequestHandler):
    server: _CallbackServer

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path != "/callback":
            # The browser can ask for other paths first, such as /favicon.ico.
            self.send_response(404)
            self.end_headers()
            return
        params = {name: values[0] for name, values in parse_qs(parsed.query).items()}
        self.server.result = params
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(_FAILURE_PAGE if "error" in params or "code" not in params else _SUCCESS_PAGE)

    def log_message(self, format, *args):
        pass


def _wait_for_callback(server: _CallbackServer, timeout: float) -> dict[str, str]:
    deadline = time.monotonic() + timeout
    server.timeout = 1
    while server.result is None:
        if time.monotonic() >= deadline:
            raise _fail("Login timed out. Please try again.")
        server.handle_request()
    return server.result


# -- Main login flow ---------------------------------------------------


def run_login_flow(api_url: str, *, timeout: float = _LOGIN_TIMEOUT_SECONDS) -> OAuthTokens:
    """Log in through the browser and return the OAuth tokens for the public API."""
    metadata = discover(api_url)
    resource = f"{api_url.rstrip('/')}{_RESOURCE_PATH}"
    verifier, challenge = _generate_pkce_pair()
    state = secrets.token_urlsafe(16)

    # RFC 8252 §7.3: a loopback IP literal on a port that the system picks. It listens before the browser opens.
    server = _CallbackServer(("127.0.0.1", 0), _CallbackHandler)
    redirect_uri = f"http://127.0.0.1:{server.server_port}/callback"
    auth_url = build_authorization_url(metadata, redirect_uri=redirect_uri, code_challenge=challenge, state=state, resource=resource)

    typer.echo("Opening browser for login...")
    typer.echo(f"If the browser doesn't open, visit: {auth_url}")
    try:
        webbrowser.open(auth_url)
        params = _wait_for_callback(server, timeout)
    except KeyboardInterrupt:
        typer.echo("\nLogin cancelled.")
        raise typer.Exit(code=1) from None
    finally:
        server.server_close()

    if params.get("state") != state:
        raise _fail("Login failed: the response does not belong to this login. Please try again.")
    # RFC 9207: the issuer in the response proves which server sent it.
    if metadata.get("authorization_response_iss_parameter_supported") and params.get("iss") != metadata["issuer"]:
        raise _fail("Login failed: the response came from an unexpected server.")
    if "error" in params:
        description = params.get("error_description")
        raise _fail(f"Login failed: {params['error']}" + (f" ({description})" if description else ""))
    if not params.get("code"):
        raise _fail("No authorization code received.")

    return _exchange_code(metadata, code=params["code"], code_verifier=verifier, redirect_uri=redirect_uri, resource=resource)
