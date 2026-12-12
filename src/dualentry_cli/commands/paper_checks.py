"""Paper check print actions the CRUD factory does not cover."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Annotated

import typer

from dualentry_cli.commands import Format, csv_ints_option
from dualentry_cli.commands.actions import run_post, show

PdfFile = typer.Option(None, "--pdf", help="Write the printed checks to this PDF file", dir_okay=False, writable=True)
TemplateId = typer.Option(None, "--template-id", help="Paper check template ID [default: the organization's default template]")


def _show_printed(data: dict, record_key: str, pdf: Path | None, output: str) -> None:
    """Save `pdf_content` (base64) when asked, and never print it in human output."""
    if pdf is not None:
        pdf.write_bytes(base64.b64decode(data["pdf_content"]))
        typer.secho(f"PDF written to {pdf}", fg=typer.colors.GREEN, err=True)
    if output == "json":
        print(json.dumps(data, indent=2))
        return
    show(data[record_key], resource="paper-check", output=output)
    if pdf is None:
        typer.echo("PDF not saved; pass --pdf FILE to save it.", err=True)


def add_paper_check_commands(app: typer.Typer) -> None:
    """Add `print-now`, `print-later` and `print-batch` to the paper-checks app."""

    @app.command("print-now")
    def print_now(
        transaction_id: int = typer.Option(..., "--transaction-id", help="ID of the direct expense, vendor payment, vendor prepayment or customer refund"),
        template_id: int | None = TemplateId,
        pdf: Path | None = PdfFile,
        output: str = Format,
    ) -> None:
        """Create a paper check for one transaction and print it now."""
        from dualentry_cli.main import get_client

        body = {"transaction_id": transaction_id, "template_id": template_id}
        data = get_client().post("/paper-checks/print-now/", json={k: v for k, v in body.items() if v is not None})
        _show_printed(data, "paper_check", pdf, output)

    @app.command("print-later")
    def print_later(
        transaction_ids: Annotated[list[int], csv_ints_option("--transaction-id", help_text="Transaction ID(s) to queue, comma-separated")],
        output: str = Format,
    ) -> None:
        """Queue paper checks for transactions, to print later with print-batch."""
        run_post("/paper-checks/print-later/", resource="paper-check", output=output, body={"transaction_ids": transaction_ids})

    @app.command("print-batch")
    def print_batch(
        check_ids: Annotated[list[int], csv_ints_option("--check-id", help_text="Queued paper check ID(s), in print order, comma-separated")],
        first_check_number: int | None = typer.Option(None, "--first-check-number", min=1, help="Number for the first check [default: next in the bank account's sequence]"),
        template_id: int | None = TemplateId,
        pdf: Path | None = PdfFile,
        output: str = Format,
    ) -> None:
        """Print queued paper checks in one batch."""
        from dualentry_cli.main import get_client

        body = {"paper_check_ids": check_ids, "first_check_number": first_check_number, "template_id": template_id}
        data = get_client().put("/paper-checks/print-batch/", json={k: v for k, v in body.items() if v is not None})
        _show_printed(data, "printed_checks", pdf, output)
