"""DualEntry CLI entry point."""

import contextlib
import os

import httpx
import typer

from dualentry_cli.auth import OAuthBearerAuth, clear_credentials, load_api_key, load_tokens, revoke_tokens, run_login_flow, store_tokens
from dualentry_cli.cli import HelpfulGroup
from dualentry_cli.commands import make_resource_app
from dualentry_cli.commands.accounts import app as accounts_app
from dualentry_cli.commands.bank_connections import app as bank_connections_app
from dualentry_cli.commands.bank_match import app as bank_match_app
from dualentry_cli.commands.classifications_lines import app as classifications_lines_app
from dualentry_cli.commands.contracts import add_contract_commands
from dualentry_cli.commands.export_jobs import app as export_jobs_app
from dualentry_cli.commands.fixed_assets import add_fixed_asset_commands
from dualentry_cli.commands.gst_tax_rates import app as gst_tax_rates_app
from dualentry_cli.commands.ije_extras import IJE_CHECKS, IJE_ONLINE_EXTRA_CHECKS, IJE_TEMPLATE
from dualentry_cli.commands.inbox import add_inbox_commands
from dualentry_cli.commands.paper_checks import add_paper_check_commands
from dualentry_cli.commands.statistical_journals import app as statistical_journals_app
from dualentry_cli.commands.webhooks import app as webhooks_app
from dualentry_cli.commands.workflows import add_workflow_commands
from dualentry_cli.config import Config

app = typer.Typer(name="dualentry", help="DualEntry accounting CLI", no_args_is_help=True, cls=HelpfulGroup)
auth_app = typer.Typer(help="Authentication commands", no_args_is_help=True, cls=HelpfulGroup)
config_app = typer.Typer(help="Configuration commands", no_args_is_help=True, cls=HelpfulGroup)
app.add_typer(auth_app, name="auth")
app.add_typer(config_app, name="config")

# Filter flags each resource's /public/v2 list endpoint declares (verified against
# the v2 OpenAPI schema); a flag left out here is one the API would silently ignore.
# Incremental sync: every v2 record list takes `ordering` and the updated_after/updated_before pair.
UPDATED = {"updated_after", "updated_before"}
SYNC = {"ordering"} | UPDATED
TXN = {"search", "status", "start_date", "end_date", "company"} | SYNC
TXN_CUSTOMER = TXN | {"customer"}
TXN_VENDOR = TXN | {"vendor"}
TXN_ALL_PARTIES = TXN | {"customer", "vendor"}

# Custom-formatted resources (use factory - output.py handles formatting via resource name)
app.add_typer(
    make_resource_app("invoices", "invoice", "invoices", has_number=True, has_patch=True, has_attachments=True, has_replace_attachments=True, filters=TXN_CUSTOMER), name="invoices"
)
app.add_typer(make_resource_app("bills", "bill", "bills", has_number=True, has_patch=True, has_attachments=True, filters=TXN_VENDOR), name="bills")
app.add_typer(accounts_app, name="accounts")  # Accounts has custom filtering (no status/date filters)

# Money-in
app.add_typer(make_resource_app("sales orders", "sales-order", "sales-orders", has_number=True, has_attachments=True, filters=TXN_CUSTOMER), name="sales-orders")
app.add_typer(make_resource_app("customer payments", "customer-payment", "customer-payments", has_number=True, has_patch=True, filters=TXN_CUSTOMER), name="customer-payments")
app.add_typer(make_resource_app("customer credits", "customer-credit", "customer-credits", has_number=True, has_patch=True, filters=TXN_CUSTOMER), name="customer-credits")
app.add_typer(
    make_resource_app("customer prepayments", "customer-prepayment", "customer-prepayments", has_number=True, has_patch=True, has_attachments=True, filters=TXN_CUSTOMER),
    name="customer-prepayments",
)
app.add_typer(
    make_resource_app(
        "customer prepayment applications",
        "customer-prepayment-application",
        "customer-prepayment-applications",
        has_number=True,
        has_patch=True,
        has_attachments=True,
        filters=TXN_CUSTOMER,
    ),
    name="customer-prepayment-applications",
)
app.add_typer(
    make_resource_app("customer deposits", "customer-deposit", "customer-deposits", has_number=True, has_attachments=True, filters=TXN_CUSTOMER), name="customer-deposits"
)
app.add_typer(make_resource_app("customer refunds", "customer-refund", "customer-refunds", has_number=True, has_attachments=True, filters=TXN_CUSTOMER), name="customer-refunds")
app.add_typer(make_resource_app("cash sales", "cash-sale", "cash-sales", has_number=True, has_attachments=True, filters=TXN_CUSTOMER), name="cash-sales")

# Money-out
app.add_typer(make_resource_app("purchase orders", "purchase-order", "purchase-orders", has_number=True, has_attachments=True, filters=TXN_VENDOR), name="purchase-orders")
app.add_typer(
    make_resource_app("vendor payments", "vendor-payment", "vendor-payments", has_number=True, has_patch=True, has_attachments=True, filters=TXN_VENDOR), name="vendor-payments"
)
app.add_typer(make_resource_app("vendor credits", "vendor-credit", "vendor-credits", has_number=True, filters=TXN_VENDOR), name="vendor-credits")
app.add_typer(make_resource_app("vendor prepayments", "vendor-prepayment", "vendor-prepayments", has_number=True, filters=TXN_VENDOR), name="vendor-prepayments")
app.add_typer(
    make_resource_app("vendor prepayment applications", "vendor-prepayment-application", "vendor-prepayment-applications", has_number=True, filters=TXN_VENDOR),
    name="vendor-prepayment-applications",
)
app.add_typer(make_resource_app("vendor refunds", "vendor-refund", "vendor-refunds", has_number=True, has_attachments=True, filters=TXN_VENDOR), name="vendor-refunds")
app.add_typer(make_resource_app("direct expenses", "direct-expense", "direct-expenses", has_number=True, has_attachments=True, filters=TXN_VENDOR), name="direct-expenses")

# Accounting
app.add_typer(
    make_resource_app("journal entries", "journal-entry", "journal-entries", has_number=True, has_attachments=True, filters=TXN_ALL_PARTIES | {"adjusting_entry"}),
    name="journal-entries",
)
app.add_typer(statistical_journals_app, name="statistical-journals")
app.add_typer(make_resource_app("bank transfers", "bank-transfer", "bank-transfers", has_number=True, filters=TXN), name="bank-transfers")
fixed_assets_app = make_resource_app(
    "fixed assets",
    "fixed-asset",
    "fixed-assets",
    has_number=True,
    has_patch=True,
    has_delete=True,
    delete_archives=True,
    filters={"search", "status", "company", "customer", "vendor"} | SYNC,
)
add_fixed_asset_commands(fixed_assets_app)
app.add_typer(fixed_assets_app, name="fixed-assets")
app.add_typer(make_resource_app("depreciation books", "depreciation-book", "depreciation-books", has_create=False, has_update=False, filters=UPDATED), name="depreciation-books")

# Entities
app.add_typer(make_resource_app("customers", "customer", "customers", has_patch=True, has_delete=True, filters={"search", "status", "company"} | SYNC), name="customers")
app.add_typer(make_resource_app("vendors", "vendor", "vendors", has_patch=True, has_delete=True, filters=TXN), name="vendors")
app.add_typer(make_resource_app("items", "item", "items", has_patch=True, has_delete=True, delete_archives=True, filters={"search", "status"} | SYNC), name="items")
app.add_typer(make_resource_app("companies", "company", "companies", has_create=False, has_update=False, filters={"search"} | SYNC), name="companies")
app.add_typer(make_resource_app("classifications", "classification", "classifications", has_patch=True, has_delete=True, filters={"search"} | SYNC), name="classifications")
app.add_typer(classifications_lines_app, name="classifications-lines")  # List-only, with line-specific filters
app.add_typer(make_resource_app("custom fields", "custom-field", "custom-fields", has_delete=True, filters={"search"} | SYNC), name="custom-fields")
app.add_typer(make_resource_app("product tax codes", "product-tax-code", "product-tax-codes", has_delete=True, filters={"search"} | SYNC), name="product-tax-codes")
app.add_typer(
    make_resource_app("VAT rates", "vat-rate", "vat-rates", has_create=False, has_update=False, filters=set()),
    name="vat-rates",
)
app.add_typer(gst_tax_rates_app, name="gst-tax-rates")  # Read-only, with country and treatment filters

# Recurring
recurring_app = typer.Typer(help="Manage recurring records", no_args_is_help=True, cls=HelpfulGroup)
RECURRING_FILTERS = {"search", "company"} | SYNC
recurring_app.add_typer(make_resource_app("recurring invoices", "recurring-invoice", "recurring/invoices", has_delete=True, filters=RECURRING_FILTERS), name="invoices")
recurring_app.add_typer(make_resource_app("recurring bills", "recurring-bill", "recurring/bills", has_delete=True, filters=RECURRING_FILTERS), name="bills")
recurring_app.add_typer(
    make_resource_app("recurring journal entries", "recurring-journal-entry", "recurring/journal-entries", has_delete=True, filters=RECURRING_FILTERS),
    name="journal-entries",
)
app.add_typer(recurring_app, name="recurring")

# Other
# Contracts name their status filter `status`, not `record_status`.
contracts_app = make_resource_app("contracts", "contract", "contracts", has_patch=True, filters=TXN_CUSTOMER, status_param="status")
add_contract_commands(contracts_app)
app.add_typer(contracts_app, name="contracts")
app.add_typer(make_resource_app("budgets", "budget", "budgets", has_create=False, has_update=False, filters={"search", "status", "company", "ordering"}), name="budgets")
workflows_app = make_resource_app("workflows", "workflow", "workflows", has_create=False, has_update=False, filters={"search", "company", "ordering"})
add_workflow_commands(workflows_app)
app.add_typer(workflows_app, name="workflows")
app.add_typer(
    make_resource_app(
        "intercompany journal entries",
        "intercompany-journal-entry",
        "intercompany-journal-entries",
        has_number=True,
        has_post=True,
        filters=TXN,
        template=IJE_TEMPLATE,
        checks=IJE_CHECKS,
        online_checks=IJE_ONLINE_EXTRA_CHECKS,
    ),
    name="intercompany-journal-entries",
)
paper_checks_app = make_resource_app(
    "paper checks", "paper-check", "paper-checks", has_create=False, has_update=False, has_delete=True, delete_archives=True, filters=(TXN_ALL_PARTIES - UPDATED)
)
add_paper_check_commands(paper_checks_app)
app.add_typer(paper_checks_app, name="paper-checks")
inbox_app = make_resource_app("inbox items", "inbox-item", "inbox", has_get=False, has_create=False, has_update=False, filters={"search"})
add_inbox_commands(inbox_app)
app.add_typer(inbox_app, name="inbox")
app.add_typer(bank_match_app, name="bank-match")
app.add_typer(bank_connections_app, name="bank-connections")
app.add_typer(export_jobs_app, name="export-jobs")
app.add_typer(webhooks_app, name="webhooks")


def version_callback(value: bool):
    if value:
        from dualentry_cli import __version__

        typer.echo(f"dualentry-cli {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: bool = typer.Option(False, "--version", "-v", help="Show version and exit.", callback=version_callback, is_eager=True),
    retry: bool = typer.Option(False, "--retry", help="Retry transient errors (429, 503) with exponential backoff."),
):
    """DualEntry accounting CLI."""
    global _retry_enabled
    _retry_enabled = retry
    from dualentry_cli.updater import check_for_updates

    check_for_updates()


@app.command()
def health():
    """Check API connectivity and status."""
    from dualentry_cli.client import APIError

    config = Config()
    try:
        client = get_client()
        data = client.get("/health/")
        typer.secho(f"API: {config.api_url}", fg=typer.colors.GREEN)
        typer.secho(f"Status: {data.get('status', 'unknown')}", fg=typer.colors.GREEN)
        typer.secho(f"Server time: {data.get('timestamp', 'unknown')}", fg=typer.colors.GREEN)
    except APIError as e:
        typer.secho(f"API error: {e.detail}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from None


@auth_app.command()
def login(api_url: str = typer.Option(None, "--api-url", help="API base URL override")):
    """Log in to DualEntry via browser."""
    config = Config()
    url = api_url or config.api_url
    tokens = run_login_flow(api_url=url)
    # End an older login: the server ends an older API key with this login, and an older OAuth login here.
    previous = load_tokens()
    if previous is not None:
        with contextlib.suppress(httpx.HTTPError, RuntimeError):
            revoke_tokens(previous)
    clear_credentials()
    store_tokens(tokens)
    # The token response names no user or organization, so keep none from an older login.
    config.organization_id = None
    config.user_email = None
    config.save()
    typer.echo(f"Logged in to {url}.")


@auth_app.command()
def logout():
    """Log out: revoke the login on the server and clear stored credentials."""
    tokens = load_tokens()
    revoke_error = None
    if tokens is not None:
        try:
            revoke_tokens(tokens)
        except (httpx.HTTPError, RuntimeError) as exc:
            revoke_error = exc
    clear_credentials()
    if revoke_error is not None:
        typer.echo(f"Removed the local credentials, but the server did not revoke the login: {revoke_error}", err=True)
        raise typer.Exit(code=1)
    typer.echo("Logged out.")


@auth_app.command()
def status():
    """Show current authentication status."""
    env_key = os.environ.get("X_API_KEY")
    if env_key:
        typer.echo("Authenticated via X_API_KEY environment variable")
        return
    tokens = load_tokens()
    api_key = None if tokens else load_api_key()
    if not tokens and not api_key:
        typer.echo("Not logged in. Run: dualentry auth login")
        raise typer.Exit(code=1)
    config = Config()
    typer.echo(f"API URL: {config.api_url}")
    if config.user_email:
        typer.echo(f"User: {config.user_email}")
    if config.organization_id:
        typer.echo(f"Organization: {config.organization_id}")
    if tokens:
        typer.echo("Authenticated via OAuth (the access token refreshes automatically)")
    else:
        typer.echo("Authenticated via API key. Run: dualentry auth login to switch to OAuth")


@config_app.command("show")
def config_show():
    """Show current configuration."""
    config = Config()
    typer.echo(f"API URL: {config.api_url}")
    typer.echo(f"Output format: {config.output}")
    if config.user_email:
        typer.echo(f"User: {config.user_email}")
    if config.organization_id:
        typer.echo(f"Organization: {config.organization_id}")


@config_app.command("set-url")
def config_set_url(url: str = typer.Argument(help="Custom API base URL")):
    """Set a custom API URL."""
    config = Config()
    config.api_url = url
    config.save()
    typer.echo(f"API URL set to {url}")


_retry_enabled: bool = False


def get_client():
    """Get an authenticated DualEntryClient."""
    from dualentry_cli.client import DualEntryClient

    config = Config()
    # X_API_KEY from the environment comes first, for CI and scripts.
    env_key = os.environ.get("X_API_KEY")
    if env_key:
        return DualEntryClient(api_url=config.api_url, api_key=env_key, retry=_retry_enabled)
    tokens = load_tokens()
    if tokens:
        return DualEntryClient(api_url=config.api_url, auth=OAuthBearerAuth(tokens, on_refresh=store_tokens), retry=_retry_enabled)
    api_key = load_api_key()
    if not api_key:
        typer.echo("Not logged in. Run: dualentry auth login")
        raise typer.Exit(code=1)
    return DualEntryClient(api_url=config.api_url, api_key=api_key, retry=_retry_enabled)


def main_entrypoint():
    """Entry point with error handling."""
    import sys

    from dualentry_cli.client import APIError

    try:
        app()
    except APIError as e:
        typer.secho(f"\n  ✗ Error: {e.detail}\n", fg=typer.colors.RED, bold=True, err=True)
        sys.exit(1)


if __name__ == "__main__":
    main_entrypoint()
