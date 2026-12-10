"""Account commands."""

from __future__ import annotations

from pathlib import Path

import typer

from dualentry_cli.cli import HelpfulGroup
from dualentry_cli.commands import AllPages, FilterValues, Format, Limit, Offset, Ordering, Search, UpdatedAfter, UpdatedBefore, _do_list, _load_json_file, with_list_filters
from dualentry_cli.commands.extra_filters import ROUTE_TO_EXTRA_FILTERS
from dualentry_cli.output import format_output

app = typer.Typer(help="Manage accounts", no_args_is_help=True, cls=HelpfulGroup)


@app.command("list")
@with_list_filters(ROUTE_TO_EXTRA_FILTERS["accounts"])
def list_accounts(
    limit: int = Limit,
    offset: int = Offset,
    all_pages: bool = AllPages,
    search: str | None = Search,
    ordering: str | None = Ordering,
    updated_after: str | None = UpdatedAfter,
    updated_before: str | None = UpdatedBefore,
    output: str = Format,
    filter_values: FilterValues | None = None,
):
    """List accounts."""
    from dualentry_cli.main import get_client

    client = get_client()
    _do_list(
        client,
        "accounts",
        "account",
        limit=limit,
        offset=offset,
        all_pages=all_pages,
        output=output,
        search=search,
        ordering=ordering,
        updated_after=updated_after,
        updated_before=updated_before,
        extra=filter_values,
    )


@app.command("get")
def get_account(
    account_id: int = typer.Argument(help="Account number"),
    output: str = Format,
):
    """Get an account by number."""
    from dualentry_cli.main import get_client

    client = get_client()
    data = client.get(f"/accounts/{account_id}/")
    format_output(data, resource="account", fmt=output)


@app.command("create")
def create_account(
    file: Path = typer.Option(..., "--file", "-f", help="JSON file with the account (name, number, account_type, ...)"),
    output: str = Format,
):
    """Create an account from a JSON file."""
    from dualentry_cli.main import get_client

    data = get_client().post("/accounts/", json=_load_json_file(file))
    format_output(data, resource="account", fmt=output)
