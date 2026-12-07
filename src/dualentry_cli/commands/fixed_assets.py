"""Fixed asset depreciation schedule, which the CRUD factory does not cover."""

from __future__ import annotations

import typer

from dualentry_cli.commands import Format, _strip_record_prefix
from dualentry_cli.commands.actions import run_get


def add_fixed_asset_commands(app: typer.Typer) -> None:
    """Add `schedule` to the fixed-assets app."""

    @app.command("schedule")
    def schedule(
        number: str = typer.Argument(help="Fixed asset number (the # column)"),
        book_id: int = typer.Argument(help="Depreciation book ID, from `dualentry depreciation-books list`"),
        from_date: str | None = typer.Option(None, "--from-date", help="First period to include (YYYY-MM-DD)"),
        to_date: str | None = typer.Option(None, "--to-date", help="Last period to include (YYYY-MM-DD)"),
        output: str = Format,
    ) -> None:
        """Show a fixed asset's depreciation schedule in one book."""
        params = {"from_date": from_date, "to_date": to_date}
        run_get(
            f"/fixed-assets/{_strip_record_prefix(number)}/schedules/{book_id}/schedule/",
            resource="depreciation-schedule",
            output=output,
            params={k: v for k, v in params.items() if v is not None},
        )
