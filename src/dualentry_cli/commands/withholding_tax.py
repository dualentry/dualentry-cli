"""Withholding tax amounts that are not on a remittance yet."""

from __future__ import annotations

import typer

from dualentry_cli.commands import AllPages, FilterValues, Format, Limit, Offset, with_list_filters
from dualentry_cli.commands.actions import make_action_app, run_list
from dualentry_cli.commands.extra_filters import ROUTE_TO_EXTRA_FILTERS

app = make_action_app("Read withholding tax amounts")


@app.command("open-items")
@with_list_filters(ROUTE_TO_EXTRA_FILTERS["withholding-tax/open-items"])
def open_items(
    company: int = typer.Option(..., "--company", help="Company ID (required)"),
    limit: int = Limit,
    offset: int = Offset,
    all_pages: bool = AllPages,
    output: str = Format,
    filter_values: FilterValues | None = None,
) -> None:
    """
    List the withheld amounts that no remittance holds.

    Send each withheld_entry_id as a line of `withholding-tax-remittances create`.
    """
    run_list(
        "withholding-tax/open-items",
        resource="withholding-tax-open-item",
        command=["withholding-tax", "open-items"],
        limit=limit,
        offset=offset,
        all_pages=all_pages,
        output=output,
        company_id=company,
        extra=filter_values,
    )
