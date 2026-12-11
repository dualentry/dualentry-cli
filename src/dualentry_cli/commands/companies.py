"""Company commands the CRUD factory does not cover."""

from __future__ import annotations

import typer

from dualentry_cli.commands import AllPages, Format, Limit, Offset
from dualentry_cli.commands.actions import run_list


def add_company_commands(app: typer.Typer) -> None:
    """Add `payment-instructions` to the companies app."""

    @app.command("payment-instructions")
    def payment_instructions(
        company_id: int = typer.Argument(help="Company ID"),
        limit: int = Limit,
        offset: int = Offset,
        all_pages: bool = AllPages,
        output: str = Format,
    ) -> None:
        """List the payment instructions of a company. To show one on an invoice, send its id as payment.id."""
        run_list(
            f"companies/{company_id}/payment_instructions",
            resource="company-payment-instruction",
            command=["companies", "payment-instructions", str(company_id)],
            limit=limit,
            offset=offset,
            all_pages=all_pages,
            output=output,
        )
