import base64
import hashlib
import json
import threading
import time
import urllib.request
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
import respx
import typer
from typer.testing import CliRunner

API = "https://api.example.com"
ISSUER = f"{API}/auth/oauth"
SUFFIX_METADATA_URL = f"{API}/.well-known/oauth-authorization-server/auth/oauth"
BARE_METADATA_URL = f"{API}/.well-known/oauth-authorization-server"
TOKEN_URL = f"{ISSUER}/token/"
REVOKE_URL = f"{ISSUER}/revoke/"
METADATA = {
    "issuer": ISSUER,
    "authorization_endpoint": f"{ISSUER}/authorize/",
    "token_endpoint": TOKEN_URL,
    "revocation_endpoint": REVOKE_URL,
    "code_challenge_methods_supported": ["S256"],
    "authorization_response_iss_parameter_supported": True,
}
TOKEN_RESPONSE = {"access_token": "de_at_new", "token_type": "Bearer", "expires_in": 900, "refresh_token": "de_rt_new"}


def make_tokens(*, expires_in: float = 900, access: str = "de_at_old", refresh: str = "de_rt_old"):
    from dualentry_cli.auth import OAuthTokens

    return OAuthTokens(access, refresh, time.time() + expires_in, TOKEN_URL, REVOKE_URL, f"{API}/public")


def form(request: httpx.Request) -> dict[str, str]:
    assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"
    return {name: values[0] for name, values in parse_qs(request.content.decode()).items()}


@pytest.fixture
def keyring_store():
    """An in-memory keyring."""
    store: dict[tuple[str, str], str] = {}
    with patch("dualentry_cli.auth.keyring") as mock_keyring:
        mock_keyring.set_password.side_effect = lambda service, name, value: store.__setitem__((service, name), value)
        mock_keyring.get_password.side_effect = lambda service, name: store.get((service, name))
        mock_keyring.delete_password.side_effect = lambda service, name: store.pop((service, name))
        yield store


@pytest.fixture
def token_file(tmp_path, monkeypatch):
    path = tmp_path / "tokens.json"
    monkeypatch.setattr("dualentry_cli.auth._TOKEN_FILE", path)
    return path


class TestPKCE:
    def test_generate_pkce_pair(self):
        from dualentry_cli.auth import _generate_pkce_pair

        verifier, challenge = _generate_pkce_pair()
        assert len(verifier) >= 43
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode("ascii")
        assert challenge == expected

    def test_rfc7636_appendix_b_vector(self):
        """Verify PKCE uses base64url(SHA256()) per RFC 7636 appendix B."""
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        expected = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
        actual = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        assert actual == expected


class TestCredentialStorage:
    def test_tokens_are_one_keyring_entry(self, keyring_store, token_file):
        from dualentry_cli.auth import load_tokens, store_tokens

        tokens = make_tokens()
        store_tokens(tokens)
        assert json.loads(keyring_store[("dualentry-cli", "oauth_tokens")])["refresh_token"] == "de_rt_old"
        assert load_tokens() == tokens
        assert not token_file.exists()

    def test_file_fallback_is_owner_only(self, token_file):
        from dualentry_cli.auth import load_tokens, store_tokens

        tokens = make_tokens()
        with patch("dualentry_cli.auth.keyring") as mock_keyring:
            mock_keyring.set_password.side_effect = RuntimeError("no keyring")
            mock_keyring.get_password.side_effect = RuntimeError("no keyring")
            store_tokens(tokens)
            assert load_tokens() == tokens
        assert token_file.stat().st_mode & 0o777 == 0o600

    @pytest.mark.usefixtures("token_file")
    def test_legacy_api_key_is_still_read(self, keyring_store):
        from dualentry_cli.auth import load_api_key

        keyring_store[("dualentry-cli", "api_key")] = "key_123"
        assert load_api_key() == "key_123"

    def test_clear_credentials_removes_tokens_and_legacy_key(self, keyring_store, token_file):
        from dualentry_cli.auth import clear_credentials, load_api_key, load_tokens, store_tokens

        store_tokens(make_tokens())
        keyring_store[("dualentry-cli", "api_key")] = "key_123"
        token_file.write_text("{}")
        clear_credentials()
        assert load_tokens() is None
        assert load_api_key() is None
        assert not token_file.exists()


class TestDiscovery:
    @respx.mock
    def test_reads_the_issuer_suffix_path_first(self):
        from dualentry_cli.auth import discover

        suffix = respx.get(SUFFIX_METADATA_URL).mock(return_value=httpx.Response(200, json=METADATA))
        bare = respx.get(BARE_METADATA_URL)
        assert discover(f"{API}/") == METADATA
        assert suffix.called
        assert not bare.called

    @respx.mock
    def test_falls_back_to_the_bare_path(self):
        from dualentry_cli.auth import discover

        respx.get(SUFFIX_METADATA_URL).mock(return_value=httpx.Response(404))
        bare_metadata = {**METADATA, "issuer": API}
        respx.get(BARE_METADATA_URL).mock(return_value=httpx.Response(200, json=bare_metadata))
        assert discover(API) == bare_metadata

    @respx.mock
    def test_refuses_metadata_of_another_issuer(self, capsys):
        """The bare path can serve another authorization server, such as the MCP one."""
        from dualentry_cli.auth import discover

        respx.get(SUFFIX_METADATA_URL).mock(return_value=httpx.Response(404))
        respx.get(BARE_METADATA_URL).mock(return_value=httpx.Response(200, json={**METADATA, "issuer": f"{API}/mcp"}))
        with pytest.raises(typer.Exit):
            discover(API)
        assert "does not offer OAuth login" in capsys.readouterr().err

    @respx.mock
    def test_refuses_a_server_without_s256(self):
        from dualentry_cli.auth import discover

        respx.get(SUFFIX_METADATA_URL).mock(return_value=httpx.Response(200, json={**METADATA, "code_challenge_methods_supported": ["plain"]}))
        with pytest.raises(typer.Exit):
            discover(API)


class TestAuthorizationUrl:
    def test_names_the_cli_client_pkce_and_loopback_redirect(self):
        from dualentry_cli.auth import build_authorization_url

        url = build_authorization_url(METADATA, redirect_uri="http://127.0.0.1:5123/callback", code_challenge="challenge", state="state", resource=f"{API}/public")
        parts = urlsplit(url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == METADATA["authorization_endpoint"]
        assert {name: values[0] for name, values in parse_qs(parts.query).items()} == {
            "response_type": "code",
            "client_id": "dualentry-cli",
            "redirect_uri": "http://127.0.0.1:5123/callback",
            "code_challenge": "challenge",
            "code_challenge_method": "S256",
            "state": "state",
            "resource": f"{API}/public",
        }


class TestLoginFlow:
    @staticmethod
    def browser(callback_params):
        """Stand in for the browser: read the authorize URL, then call the loopback redirect."""

        def open_url(url):
            query = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
            params = callback_params(query)

            def visit():
                with urllib.request.urlopen(f"{query['redirect_uri']}?{urlencode(params)}", timeout=5) as response:  # noqa: S310
                    response.read()

            threading.Thread(target=visit, daemon=True).start()
            return True

        return open_url

    @respx.mock
    def test_login_exchanges_the_code_for_tokens(self):
        from dualentry_cli.auth import run_login_flow

        respx.get(SUFFIX_METADATA_URL).mock(return_value=httpx.Response(200, json=METADATA))
        token = respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json=TOKEN_RESPONSE))
        respx.route(host="127.0.0.1").pass_through()
        seen = {}

        def callback(query):
            seen.update(query)
            return {"code": "code_123", "state": query["state"], "iss": ISSUER}

        with patch("dualentry_cli.auth.webbrowser.open", side_effect=self.browser(callback)):
            tokens = run_login_flow(API, timeout=10)

        assert seen["redirect_uri"].startswith("http://127.0.0.1:")
        assert seen["redirect_uri"].endswith("/callback")
        sent = form(token.calls[0].request)
        verifier = sent["code_verifier"]
        assert base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode() == seen["code_challenge"]
        assert sent == {
            "grant_type": "authorization_code",
            "client_id": "dualentry-cli",
            "code": "code_123",
            "code_verifier": verifier,
            "redirect_uri": seen["redirect_uri"],
            "resource": f"{API}/public",
        }
        assert tokens.access_token == "de_at_new"
        assert tokens.refresh_token == "de_rt_new"
        assert tokens.revocation_endpoint == REVOKE_URL
        assert 880 < tokens.expires_at - time.time() <= 900

    @pytest.mark.parametrize(
        ("callback", "message"),
        [
            (lambda _q: {"code": "c", "state": "other", "iss": ISSUER}, "does not belong to this login"),
            (lambda q: {"code": "c", "state": q["state"], "iss": "https://evil.example.com"}, "unexpected server"),
            (lambda q: {"error": "access_denied", "state": q["state"], "iss": ISSUER}, "Login failed: access_denied"),
        ],
    )
    @respx.mock
    def test_login_refuses_a_bad_callback(self, callback, message, capsys):
        from dualentry_cli.auth import run_login_flow

        respx.get(SUFFIX_METADATA_URL).mock(return_value=httpx.Response(200, json=METADATA))
        token = respx.post(TOKEN_URL)
        respx.route(host="127.0.0.1").pass_through()
        with patch("dualentry_cli.auth.webbrowser.open", side_effect=self.browser(callback)), pytest.raises(typer.Exit):
            run_login_flow(API, timeout=10)
        assert message in capsys.readouterr().err
        assert not token.called

    @respx.mock
    def test_login_times_out(self, capsys):
        from dualentry_cli.auth import run_login_flow

        respx.get(SUFFIX_METADATA_URL).mock(return_value=httpx.Response(200, json=METADATA))
        with patch("dualentry_cli.auth.webbrowser.open"), pytest.raises(typer.Exit):
            run_login_flow(API, timeout=0.5)
        assert "timed out" in capsys.readouterr().err


class TestRefreshAndRevoke:
    @respx.mock
    def test_refresh_sends_the_refresh_token(self):
        from dualentry_cli.auth import refresh_tokens

        route = respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json=TOKEN_RESPONSE))
        tokens = refresh_tokens(make_tokens())
        assert form(route.calls[0].request) == {"grant_type": "refresh_token", "client_id": "dualentry-cli", "refresh_token": "de_rt_old", "resource": f"{API}/public"}
        assert (tokens.access_token, tokens.refresh_token) == ("de_at_new", "de_rt_new")

    @respx.mock
    def test_refused_refresh_asks_for_login(self):
        from dualentry_cli.auth import refresh_tokens
        from dualentry_cli.client import APIError

        respx.post(TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))
        with pytest.raises(APIError) as exc:
            refresh_tokens(make_tokens())
        assert exc.value.status_code == 401
        assert "dualentry auth login" in exc.value.detail

    @respx.mock
    def test_revoke_posts_the_refresh_token(self):
        from dualentry_cli.auth import revoke_tokens

        route = respx.post(REVOKE_URL).mock(return_value=httpx.Response(200, json={}))
        revoke_tokens(make_tokens())
        assert form(route.calls[0].request) == {"token": "de_rt_old", "token_type_hint": "refresh_token", "client_id": "dualentry-cli"}


@pytest.mark.usefixtures("keyring_store", "token_file")
class TestBearerClient:
    @staticmethod
    def client(tokens, stored=None):
        from dualentry_cli.auth import OAuthBearerAuth
        from dualentry_cli.client import DualEntryClient

        stored = stored if stored is not None else []
        return DualEntryClient(api_url=API, auth=OAuthBearerAuth(tokens, on_refresh=stored.append))

    @respx.mock
    def test_sends_bearer_and_no_api_key(self):
        route = respx.get(f"{API}/public/v2/invoices/").mock(return_value=httpx.Response(200, json={"items": []}))
        self.client(make_tokens()).get("/invoices/")
        headers = route.calls[0].request.headers
        assert headers["Authorization"] == "Bearer de_at_old"
        assert "X-API-KEY" not in headers

    @respx.mock
    def test_refreshes_before_expiry(self):
        refresh = respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json=TOKEN_RESPONSE))
        route = respx.get(f"{API}/public/v2/invoices/").mock(return_value=httpx.Response(200, json={"items": []}))
        stored = []
        self.client(make_tokens(expires_in=30), stored).get("/invoices/")
        assert refresh.call_count == 1
        assert route.calls[0].request.headers["Authorization"] == "Bearer de_at_new"
        assert stored[0].refresh_token == "de_rt_new"

    @respx.mock
    def test_refreshes_and_retries_once_on_401(self):
        refresh = respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json=TOKEN_RESPONSE))
        route = respx.get(f"{API}/public/v2/invoices/").mock(side_effect=[httpx.Response(401), httpx.Response(200, json={"items": []})])
        assert self.client(make_tokens()).get("/invoices/") == {"items": []}
        assert refresh.call_count == 1
        assert [call.request.headers["Authorization"] for call in route.calls] == ["Bearer de_at_old", "Bearer de_at_new"]

    @respx.mock
    def test_second_401_is_an_error(self):
        from dualentry_cli.client import APIError

        respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json=TOKEN_RESPONSE))
        route = respx.get(f"{API}/public/v2/invoices/").mock(return_value=httpx.Response(401))
        with pytest.raises(APIError) as exc:
            self.client(make_tokens()).get("/invoices/")
        assert exc.value.status_code == 401
        assert route.call_count == 2

    @respx.mock
    def test_uses_tokens_that_another_process_refreshed(self):
        from dualentry_cli.auth import store_tokens

        store_tokens(make_tokens(access="de_at_other", refresh="de_rt_other"))
        refresh = respx.post(TOKEN_URL)
        route = respx.get(f"{API}/public/v2/invoices/").mock(side_effect=[httpx.Response(401), httpx.Response(200, json={"items": []})])
        self.client(make_tokens()).get("/invoices/")
        assert not refresh.called
        assert route.calls[1].request.headers["Authorization"] == "Bearer de_at_other"


@pytest.mark.usefixtures("keyring_store", "token_file")
class TestAuthCommands:
    runner = CliRunner()

    @pytest.fixture(autouse=True)
    def config_dir(self, tmp_path, monkeypatch):
        monkeypatch.setattr("dualentry_cli.config._DEFAULT_CONFIG_DIR", tmp_path / "config")
        monkeypatch.setenv("DUALENTRY_API_URL", API)
        monkeypatch.delenv("X_API_KEY", raising=False)

    def test_login_stores_tokens_and_drops_the_legacy_key(self, keyring_store):
        from dualentry_cli.auth import load_api_key, load_tokens
        from dualentry_cli.main import app

        keyring_store[("dualentry-cli", "api_key")] = "key_123"
        tokens = make_tokens(access="de_at_new", refresh="de_rt_new")
        with patch("dualentry_cli.main.run_login_flow", return_value=tokens):
            result = self.runner.invoke(app, ["auth", "login"])
        assert result.exit_code == 0, result.output
        assert f"Logged in to {API}." in result.output
        assert load_tokens() == tokens
        assert load_api_key() is None

    @respx.mock
    def test_logout_revokes_on_the_server(self):
        from dualentry_cli.auth import load_tokens, store_tokens
        from dualentry_cli.main import app

        store_tokens(make_tokens())
        revoke = respx.post(REVOKE_URL).mock(return_value=httpx.Response(200, json={}))
        result = self.runner.invoke(app, ["auth", "logout"])
        assert result.exit_code == 0, result.output
        assert "Logged out." in result.output
        assert form(revoke.calls[0].request)["token"] == "de_rt_old"
        assert load_tokens() is None

    @respx.mock
    def test_logout_reports_a_failed_revocation(self):
        from dualentry_cli.auth import load_tokens, store_tokens
        from dualentry_cli.main import app

        store_tokens(make_tokens())
        respx.post(REVOKE_URL).mock(return_value=httpx.Response(503))
        result = self.runner.invoke(app, ["auth", "logout"])
        assert result.exit_code == 1
        assert "the server did not revoke the login" in result.output
        assert load_tokens() is None

    def test_status_names_oauth(self):
        from dualentry_cli.auth import store_tokens
        from dualentry_cli.main import app

        store_tokens(make_tokens())
        result = self.runner.invoke(app, ["auth", "status"])
        assert result.exit_code == 0
        assert "Authenticated via OAuth" in result.output

    def test_get_client_prefers_x_api_key_from_env(self, monkeypatch):
        from dualentry_cli.auth import store_tokens
        from dualentry_cli.main import get_client

        store_tokens(make_tokens())
        monkeypatch.setenv("X_API_KEY", "env_key")
        client = get_client()
        assert client._client.headers["X-API-KEY"] == "env_key"
        assert client._client.auth is None

    def test_get_client_uses_oauth_tokens(self):
        from dualentry_cli.auth import OAuthBearerAuth, store_tokens
        from dualentry_cli.main import get_client

        store_tokens(make_tokens())
        client = get_client()
        assert isinstance(client._client.auth, OAuthBearerAuth)
        assert "X-API-KEY" not in client._client.headers
