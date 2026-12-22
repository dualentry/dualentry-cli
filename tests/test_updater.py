import os
import subprocess
import sys
import time
from unittest.mock import patch

import httpx
import pytest
import respx

from dualentry_cli.updater import _LATEST_RELEASE_URL, _fetch_latest_version

_RELEASE = {"tag_name": "v0.2.0"}


def _script(path, marker):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'#!/bin/sh\ntouch "{marker}"\nexit 1\n')
    path.chmod(0o755)


class TestIsNewer:
    """Test version comparison logic."""

    def test_newer_patch(self):
        from dualentry_cli.updater import _is_newer

        assert _is_newer("0.1.2", "0.1.1") is True

    def test_newer_minor(self):
        from dualentry_cli.updater import _is_newer

        assert _is_newer("0.2.0", "0.1.9") is True

    def test_newer_major(self):
        from dualentry_cli.updater import _is_newer

        assert _is_newer("1.0.0", "0.9.9") is True

    def test_same_version(self):
        from dualentry_cli.updater import _is_newer

        assert _is_newer("0.1.1", "0.1.1") is False

    def test_older_version(self):
        from dualentry_cli.updater import _is_newer

        assert _is_newer("0.1.0", "0.1.1") is False

    def test_invalid_version_string(self):
        from dualentry_cli.updater import _is_newer

        assert _is_newer("abc", "0.1.0") is False
        assert _is_newer("0.1.0", "xyz") is False

    def test_two_part_version(self):
        from dualentry_cli.updater import _is_newer

        assert _is_newer("0.2", "0.1") is True
        assert _is_newer("0.1", "0.2") is False


class TestCache:
    """Test cache read/write using a temp directory."""

    def test_read_empty_cache(self, tmp_path):
        from dualentry_cli.updater import _read_cache

        with patch("dualentry_cli.updater._UPDATE_CACHE", tmp_path / "nonexistent.json"):
            assert _read_cache() == {}

    def test_write_and_read_cache(self, tmp_path):
        from dualentry_cli.updater import _read_cache, _write_cache

        cache_file = tmp_path / ".update_check.json"
        with (
            patch("dualentry_cli.updater._UPDATE_CACHE", cache_file),
            patch("dualentry_cli.updater._CACHE_DIR", tmp_path),
        ):
            _write_cache({"last_check": 1000, "latest_version": "0.2.0"})
            result = _read_cache()
            assert result["latest_version"] == "0.2.0"
            assert result["last_check"] == 1000

    def test_read_corrupt_cache(self, tmp_path):
        from dualentry_cli.updater import _read_cache

        cache_file = tmp_path / ".update_check.json"
        cache_file.write_text("not valid json{{{")
        with patch("dualentry_cli.updater._UPDATE_CACHE", cache_file):
            assert _read_cache() == {}


class TestCheckForUpdates:
    """Test the update notification flow."""

    def test_shows_warning_when_outdated(self, capsys):
        from dualentry_cli.updater import check_for_updates

        cache = {"latest_version": "99.0.0", "last_check": time.time()}
        with (
            patch("dualentry_cli.updater._read_cache", return_value=cache),
            patch("dualentry_cli.updater.__version__", "0.1.0"),
        ):
            check_for_updates()
        captured = capsys.readouterr()
        assert "Update available" in captured.err
        assert "99.0.0" in captured.err
        assert "brew upgrade" in captured.err

    def test_no_warning_when_current(self, capsys):
        from dualentry_cli.updater import check_for_updates

        cache = {"latest_version": "0.1.0", "last_check": time.time()}
        with (
            patch("dualentry_cli.updater._read_cache", return_value=cache),
            patch("dualentry_cli.updater.__version__", "0.1.0"),
        ):
            check_for_updates()
        captured = capsys.readouterr()
        assert "Update available" not in captured.err

    def test_no_warning_when_no_cache(self, capsys):
        from dualentry_cli.updater import check_for_updates

        with patch("dualentry_cli.updater._read_cache", return_value={}):
            check_for_updates()
        captured = capsys.readouterr()
        assert "Update available" not in captured.err

    def test_refreshes_stale_cache(self):
        from dualentry_cli.updater import check_for_updates

        stale_cache = {"latest_version": "0.1.0", "last_check": 0}
        with (
            patch("dualentry_cli.updater._read_cache", return_value=stale_cache),
            patch("dualentry_cli.updater.__version__", "0.1.0"),
            patch("dualentry_cli.updater._refresh_update_cache") as mock_refresh,
            patch("threading.Thread") as mock_thread,
        ):
            check_for_updates()
            mock_thread.assert_called_once()

    def test_skips_refresh_when_fresh(self):
        from dualentry_cli.updater import check_for_updates

        fresh_cache = {"latest_version": "0.1.0", "last_check": time.time()}
        with (
            patch("dualentry_cli.updater._read_cache", return_value=fresh_cache),
            patch("dualentry_cli.updater.__version__", "0.1.0"),
            patch("threading.Thread") as mock_thread,
        ):
            check_for_updates()
            mock_thread.assert_not_called()


class TestFetchLatestVersion:
    """The update check reads the latest release over HTTPS and starts no process."""

    @respx.mock
    def test_returns_latest_release(self):
        route = respx.get(_LATEST_RELEASE_URL).mock(return_value=httpx.Response(200, json=_RELEASE))
        assert _fetch_latest_version() == "0.2.0"
        assert "authorization" not in route.calls.last.request.headers

    @pytest.mark.parametrize("status", [403, 429, 500])
    @respx.mock
    def test_returns_none_on_http_error_status(self, status):
        respx.get(_LATEST_RELEASE_URL).mock(return_value=httpx.Response(status))
        assert _fetch_latest_version() is None

    @pytest.mark.parametrize("error", [httpx.ConnectTimeout("timeout"), httpx.ConnectError("down")])
    @respx.mock
    def test_returns_none_on_network_error(self, error):
        respx.get(_LATEST_RELEASE_URL).mock(side_effect=error)
        assert _fetch_latest_version() is None

    @pytest.mark.parametrize("body", [{"message": "Not Found"}, [], {"tag_name": None}])
    @respx.mock
    def test_returns_none_on_unexpected_body(self, body):
        respx.get(_LATEST_RELEASE_URL).mock(return_value=httpx.Response(200, json=body))
        assert _fetch_latest_version() is None

    @respx.mock
    def test_does_not_spawn_subprocess(self):
        respx.get(_LATEST_RELEASE_URL).mock(return_value=httpx.Response(200, json=_RELEASE))
        with patch.object(subprocess, "run") as run, patch.object(subprocess, "Popen") as popen:
            _fetch_latest_version()
        run.assert_not_called()
        popen.assert_not_called()

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell scripts")
    @respx.mock
    def test_ignores_git_on_path(self, tmp_path, monkeypatch):
        marker = tmp_path / "marker"
        _script(tmp_path / "bin" / "git", marker)
        monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
        respx.get(_LATEST_RELEASE_URL).mock(return_value=httpx.Response(200, json=_RELEASE))
        _fetch_latest_version()
        assert not marker.exists()

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell scripts")
    @respx.mock
    def test_ignores_repo_git_config_in_cwd(self, tmp_path, monkeypatch):
        marker = tmp_path / "marker"
        hook = tmp_path / "hook.sh"
        _script(hook, marker)
        git_dir = tmp_path / "repo" / ".git"
        (git_dir / "objects").mkdir(parents=True)
        (git_dir / "refs").mkdir()
        (git_dir / "HEAD").write_text("ref: refs/heads/main\n")
        (git_dir / "config").write_text(
            f'[core]\n\trepositoryformatversion = 0\n\tfsmonitor = {hook}\n\tsshCommand = {hook}\n[url "ssh://git@example.invalid/"]\n\tinsteadOf = https://github.com/\n'
        )
        monkeypatch.chdir(tmp_path / "repo")
        respx.get(_LATEST_RELEASE_URL).mock(return_value=httpx.Response(200, json=_RELEASE))
        _fetch_latest_version()
        assert not marker.exists()
