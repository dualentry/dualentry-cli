"""Quote (CPQ) commands."""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import typer

from dualentry_cli.cli import HelpfulGroup
from dualentry_cli.client import APIError
from dualentry_cli.commands import ApplyDefaultClassifications, Format, post_create
from dualentry_cli.commands.actions import load_json_file
from dualentry_cli.output import format_output

_REFERENCE_RE = re.compile(r"QT-?([0-9]+)", re.IGNORECASE)
_DISPLAY_OPTION_KEYS = ("headline_total", "total_rows", "year_by_year")

QUOTE_TEMPLATE = {
    "company_id": 1,
    "customer_id": 1,
    "email": "buyer@example.com",
    "currency_iso_4217_code": "USD",
    "close_date": "2026-01-15",
    "contract_start_date": "2026-02-01",
    "contract_end_type": "after",
    "number_of_months": 12,
    "record_status": "draft",
    "items": [
        {"item_id": 1, "quantity": 1, "rate": 5000, "position": 1, "memo": "Implementation"},
        {"item_id": 2, "quantity": 10, "rate": 50, "position": 2, "billing_frequency": "monthly", "billing_interval": 1, "memo": "Seats, per month"},
    ],
    "recipients": [
        {"side": "buyer", "name": "Ana Diaz", "email": "buyer@example.com", "position": 1, "signing_order": 1},
        {"side": "company", "name": "Sam Lee", "email": "sales@example.com", "position": 1, "signing_order": 2},
    ],
}

Quote = typer.Argument(help="Quote number (e.g. 12) or ID from 'quotes list' (e.g. QT-45)")
DisplayOptions = typer.Option(
    None,
    "--display-options",
    help='Override document settings in the file with JSON, e.g. \'{"headline_total": "annual", "total_rows": ["one_time", "tcv"], "year_by_year": true}\'',
)


class QuoteGroup(HelpfulGroup):
    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except APIError as exc:
            if exc.status_code == 402:
                raise APIError(402, "Quotes require an active CPQ subscription for your organization.") from exc
            raise


def _client():
    from dualentry_cli.main import get_client

    return get_client()


def quote_number(client, reference: str) -> str:
    """Resolve a quote number or QT-<id> reference to the quote number the API routes on."""
    raw = reference.strip()
    if match := _REFERENCE_RE.fullmatch(raw):
        if match.group(1).startswith("0"):
            raise typer.BadParameter("Use an ID from 'quotes list'. For a company quote code, look up the quote with 'quotes list --code'.")
        quote_id = int(match.group(1))
        items = client.get("/quotes/", params={"id": quote_id, "limit": 1}).get("items", [])
        if not items or items[0].get("id") != quote_id or items[0].get("number") is None:
            raise APIError(404, f"Quote {raw} not found.")
        return str(items[0]["number"])
    if raw.isascii() and raw.isdigit():
        return raw
    typer.secho(f"Error: '{reference}' is not a quote number or QT- ID.", fg=typer.colors.RED, err=True)
    raise typer.Exit(code=2)


def get_quote(quote: str = Quote, output: str = Format):
    """Show a quote by number or ID, including billing totals and signing order."""
    client = _client()
    format_output(client.get(f"/quotes/{quote_number(client, quote)}/"), resource="quote", fmt=output)


def get_quote_by_id(record_id: str = typer.Argument(help="Quote ID (e.g. QT-45 or 45)"), output: str = Format):
    """Get a quote by ID."""
    raw = record_id.strip()
    get_quote(f"QT-{raw}" if raw.isdigit() else raw, output)


def _read_object(file: Path) -> dict:
    payload = load_json_file(file)
    if not isinstance(payload, dict):
        raise typer.BadParameter("Expected a JSON object.", param_hint="--file")
    return payload


def _quote_payload(file: Path | None, display_options: str | None) -> dict:
    payload = _read_object(file) if file else {}
    if "display_options" in payload:
        raise typer.BadParameter("Use document_headline_total, document_total_rows and document_year_by_year or pass --display-options.", param_hint="--file")
    if display_options is None:
        return payload
    try:
        options = json.loads(display_options)
    except json.JSONDecodeError as e:
        typer.secho(f"Error: --display-options is not valid JSON: {e.msg}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from None
    if not isinstance(options, dict) or set(options) - set(_DISPLAY_OPTION_KEYS):
        typer.secho(f"Error: --display-options accepts {', '.join(_DISPLAY_OPTION_KEYS)}.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    return payload | {f"document_{key}": option for key, option in options.items()}


def create_quote(
    file: Path = typer.Option(..., "--file", "-f", help="JSON file with the quote (see `dualentry quotes template`)"),
    apply_default_classifications: str | None = ApplyDefaultClassifications,
    display_options: str | None = DisplayOptions,
    output: str = Format,
):
    """
    Create a quote from a JSON file.

    Set record_status to "draft" to save the quote or "posted" (the default) to submit it for approval.
    On recurring lines, rate is the price per billing period. Set signing_order on each signer in recipients.
    """
    payload = _quote_payload(file, display_options)
    format_output(post_create(_client(), "quotes", payload, apply_default_classifications), resource="quote", fmt=output)


def update_quote(
    quote: str = Quote,
    file: Path = typer.Option(..., "--file", "-f", help="Full quote JSON with all lines to keep"),
    display_options: str | None = DisplayOptions,
    output: str = Format,
):
    """
    Replace a quote from a JSON file (PUT). Use patch for partial changes.

    Include existing line and recipient IDs to keep them.
    Omitted recipients, enforce_signing_order and document settings are preserved.
    Set record_status to "draft" to save without submitting.
    """
    payload = _quote_payload(file, display_options)
    client = _client()
    format_output(client.put(f"/quotes/{quote_number(client, quote)}/", json=payload), resource="quote", fmt=output)


def patch_quote(
    quote: str = Quote,
    file: Path | None = typer.Option(None, "--file", "-f", help="JSON file with the fields to change"),
    display_options: str | None = DisplayOptions,
    output: str = Format,
):
    """
    Update a quote. Only the fields you send change.

    Sending "items" or "recipients" replaces the saved list. Include each entry to keep with its id.
    A line sent without billing fields becomes a one-time line.
    """
    payload = _quote_payload(file, display_options)
    if not payload:
        typer.secho("Error: provide --file and/or --display-options.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    client = _client()
    format_output(client.patch(f"/quotes/{quote_number(client, quote)}/", json=payload), resource="quote", fmt=output)


def submit_quote(quote: str = Quote, output: str = Format):
    """Submit a draft or rejected quote for approval."""
    client = _client()
    format_output(client.patch(f"/quotes/{quote_number(client, quote)}/", json={"record_status": "posted"}), resource="quote", fmt=output)


def send_quote(
    quote: str = Quote,
    file: Path | None = typer.Option(None, "--file", "-f", help="JSON request body"),
    output: str = Format,
    to: list[str] = typer.Option([], "--to", help="Recipient address. Repeat for more. Defaults to the quote's buyers"),
    cc: list[str] = typer.Option([], "--cc", help="CC address. Repeat for more"),
    bcc: list[str] = typer.Option([], "--bcc", help="BCC address. Repeat for more"),
    subject: str | None = typer.Option(None, "--subject", help="Defaults to the organization's quote email subject"),
    message: str | None = typer.Option(None, "--message", help="Defaults to the organization's quote email message"),
    pdf: Path | None = typer.Option(None, "--pdf", help="Attach your own PDF to a quote without signers"),
    no_pdf: bool = typer.Option(False, "--no-pdf", help="Send without attaching the PDF"),
):
    """
    Queue an approved quote for email.

    DualEntry generates the PDF and invites signers in order by default.
    If enforce_signing_order is false, all signers are invited at once.
    """
    if pdf and no_pdf:
        typer.secho("Error: use --pdf or --no-pdf, not both.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    body = _read_object(file) if file else {}
    options: dict = {"to_emails": to, "cc_emails": cc, "bcc_emails": bcc, "subject": subject, "message": message}
    body.update({key: value for key, value in options.items() if value not in (None, [])})
    if pdf:
        try:
            content = pdf.read_bytes()
        except OSError as exc:
            raise typer.BadParameter(f"Cannot read PDF: {exc}", param_hint="--pdf") from None
        if not content:
            raise typer.BadParameter("PDF is empty.", param_hint="--pdf")
        body |= {"attach_pdf": True, "pdf_content": base64.b64encode(content).decode()}
    elif no_pdf:
        body["attach_pdf"] = False
        body.pop("pdf_content", None)
    client = _client()
    number = quote_number(client, quote)
    result = client.post(f"/quotes/{number}/send/", json=body)
    if output == "json":
        format_output(result, fmt=output)
    else:
        typer.secho(f"Quote {number} queued for sending.", fg=typer.colors.GREEN)


def add_quote_commands(app: typer.Typer) -> None:
    app.command("get")(get_quote)
    app.command("get-number", help="Get a quote by number.")(get_quote)
    app.command("get-id")(get_quote_by_id)
    app.command("create")(create_quote)
    app.command("update")(update_quote)
    app.command("patch")(patch_quote)
    app.command("submit")(submit_quote)
    app.command("send")(send_quote)
