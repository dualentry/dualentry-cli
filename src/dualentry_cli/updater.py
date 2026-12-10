"""Auto-update checker for DualEntry CLI."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
import typer

from dualentry_cli import __version__

_CACHE_DIR = Path.home() / ".dualentry"
_UPDATE_CACHE = _CACHE_DIR / ".update_check.json"
_CHECK_INTERVAL = 86400  # 24 hours
_TAGS_URL = "https://api.github.com/repos/dualentry/dualentry-cli/git/matching-refs/tags/v"


def _read_cache() -> dict:
    if not _UPDATE_CACHE.exists():
        return {}
    try:
        return json.loads(_UPDATE_CACHE.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def _write_cache(data: dict) -> None:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    _UPDATE_CACHE.write_text(json.dumps(data))


def _fetch_latest_version() -> str | None:
    """Fetch the highest v* tag of the CLI repository from the GitHub API."""
    try:
        response = httpx.get(
            _TAGS_URL,
            timeout=5.0,
            headers={"Accept": "application/vnd.github+json", "User-Agent": f"dualentry-cli/{__version__}"},
        )
        if response.status_code != httpx.codes.OK:
            return None
        data = response.json()
        if not isinstance(data, list):
            return None
        tags = [item["ref"].removeprefix("refs/tags/v") for item in data if isinstance(item, dict) and isinstance(item.get("ref"), str) and item["ref"].startswith("refs/tags/v")]
        if not tags:
            return None
        tags.sort(key=lambda v: [int(x) for x in v.split(".")], reverse=True)
        return tags[0]
    except (httpx.HTTPError, ValueError):
        return None


def check_for_updates() -> None:
    """Show update notice from last cached check, then refresh cache in background."""
    cache = _read_cache()

    cached_latest = cache.get("latest_version")
    if cached_latest and cached_latest != __version__ and _is_newer(cached_latest, __version__):
        typer.secho(
            f"\n  ⚠ Update available: {__version__} → {cached_latest}",
            fg=typer.colors.YELLOW,
            bold=True,
            err=True,
        )
        typer.secho(
            "    brew upgrade dualentry  or  uv tool upgrade dualentry-cli\n",
            fg=typer.colors.YELLOW,
            err=True,
        )

    # Refresh cache in background if stale
    last_check = cache.get("last_check", 0)
    if time.time() - last_check >= _CHECK_INTERVAL:
        import threading

        threading.Thread(target=_refresh_update_cache, daemon=True).start()


def _refresh_update_cache() -> None:
    """Fetch latest version and update the cache file (runs in background thread)."""
    latest = _fetch_latest_version()
    _write_cache({"last_check": time.time(), "latest_version": latest})


def _is_newer(latest: str, current: str) -> bool:
    try:
        latest_parts = [int(x) for x in latest.split(".")]
        current_parts = [int(x) for x in current.split(".")]
    except ValueError:
        return False
    else:
        return latest_parts > current_parts
