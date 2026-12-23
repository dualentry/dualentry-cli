"""DualEntry CLI entry point."""

import os

import typer

from dualentry_cli.auth import clear_credentials, load_api_key, run_login_flow, store_api_key
from dualentry_cli.cli import HelpfulGroup
from dualentry_cli.commands import Action, ActionBody, make_resource_app
from dualentry_cli.commands.accounts import app as accounts_app
from dualentry_cli.commands.bank_connections import app as bank_connections_app
from dualentry_cli.commands.bank_match import app as bank_match_app
from dualentry_cli.commands.classifications_lines import app as classifications_lines_app
from dualentry_cli.commands.companies import add_company_commands
from dualentry_cli.commands.contracts import add_contract_commands
from dualentry_cli.commands.export_jobs import app as export_jobs_app
from dualentry_cli.commands.extra_filters import ROUTE_TO_EXTRA_FILTERS
from dualentry_cli.commands.fixed_assets import add_fixed_asset_commands
from dualentry_cli.commands.gst_tax_rates import app as gst_tax_rates_app
from dualentry_cli.commands.ije_extras import IJE_CHECKS, IJE_ONLINE_EXTRA_CHECKS, IJE_TEMPLATE
from dualentry_cli.commands.inbox import add_inbox_commands
from dualentry_cli.commands.intercompany_bill_jobs import app as intercompany_bill_jobs_app
from dualentry_cli.commands.merge import add_merge_command
from dualentry_cli.commands.paper_checks import add_paper_check_commands
from dualentry_cli.commands.quotes import QUOTE_TEMPLATE, QuoteGroup, add_quote_commands
from dualentry_cli.commands.statistical_journals import app as statistical_journals_app
from dualentry_cli.commands.taxes import app as taxes_app
from dualentry_cli.commands.webhooks import app as webhooks_app
from dualentry_cli.commands.withholding_tax import app as withholding_tax_app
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
    make_resource_app(
        "invoices",
        "invoice",
        "invoices",
        has_number=True,
        has_patch=True,
        has_attachments=True,
        has_replace_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["invoices"],
        has_default_classifications=True,
        has_lines=True,
        has_pdf=True,
        actions=(
            Action(
                "send",
                "Email an invoice with its PDF attached. The file can set to_emails, cc_emails, bcc_emails, subject and message; omitted fields fall back to the customer email and the email templates.",
            ),
        ),
        filters=TXN_CUSTOMER,
    ),
    name="invoices",
)
app.add_typer(
    make_resource_app(
        "bills",
        "bill",
        "bills",
        has_number=True,
        has_patch=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["bills"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_VENDOR,
    ),
    name="bills",
)
app.add_typer(accounts_app, name="accounts")  # Accounts has custom filtering (no status/date filters)

# Money-in
app.add_typer(
    make_resource_app(
        "sales orders",
        "sales-order",
        "sales-orders",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["sales-orders"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_CUSTOMER,
    ),
    name="sales-orders",
)
app.add_typer(
    make_resource_app(
        "customer payments",
        "customer-payment",
        "customer-payments",
        has_number=True,
        has_patch=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["customer-payments"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_CUSTOMER,
    ),
    name="customer-payments",
)
app.add_typer(
    make_resource_app(
        "customer credits",
        "customer-credit",
        "customer-credits",
        has_number=True,
        has_patch=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["customer-credits"],
        has_default_classifications=True,
        has_lines=True,
        has_pdf=True,
        filters=TXN_CUSTOMER,
    ),
    name="customer-credits",
)
app.add_typer(
    make_resource_app(
        "customer prepayments",
        "customer-prepayment",
        "customer-prepayments",
        has_number=True,
        has_patch=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["customer-prepayments"],
        has_default_classifications=True,
        filters=TXN_CUSTOMER,
    ),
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
        extra_filters=ROUTE_TO_EXTRA_FILTERS["customer-prepayment-applications"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_CUSTOMER,
    ),
    name="customer-prepayment-applications",
)
app.add_typer(
    make_resource_app(
        "customer deposits",
        "customer-deposit",
        "customer-deposits",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["customer-deposits"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_CUSTOMER,
    ),
    name="customer-deposits",
)
app.add_typer(
    make_resource_app(
        "customer refunds",
        "customer-refund",
        "customer-refunds",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["customer-refunds"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_CUSTOMER,
    ),
    name="customer-refunds",
)
app.add_typer(
    make_resource_app(
        "cash sales",
        "cash-sale",
        "cash-sales",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["cash-sales"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_CUSTOMER,
    ),
    name="cash-sales",
)

# Money-out
app.add_typer(
    make_resource_app(
        "purchase orders",
        "purchase-order",
        "purchase-orders",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["purchase-orders"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_VENDOR,
    ),
    name="purchase-orders",
)
app.add_typer(
    make_resource_app(
        "vendor payments",
        "vendor-payment",
        "vendor-payments",
        has_number=True,
        has_patch=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["vendor-payments"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_VENDOR,
    ),
    name="vendor-payments",
)
app.add_typer(
    make_resource_app(
        "vendor credits",
        "vendor-credit",
        "vendor-credits",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["vendor-credits"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_VENDOR,
    ),
    name="vendor-credits",
)
app.add_typer(
    make_resource_app(
        "vendor prepayments",
        "vendor-prepayment",
        "vendor-prepayments",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["vendor-prepayments"],
        has_default_classifications=True,
        filters=TXN_VENDOR,
    ),
    name="vendor-prepayments",
)
app.add_typer(
    make_resource_app(
        "vendor prepayment applications",
        "vendor-prepayment-application",
        "vendor-prepayment-applications",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["vendor-prepayment-applications"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_VENDOR,
    ),
    name="vendor-prepayment-applications",
)
app.add_typer(
    make_resource_app(
        "vendor refunds",
        "vendor-refund",
        "vendor-refunds",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["vendor-refunds"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_VENDOR,
    ),
    name="vendor-refunds",
)
app.add_typer(
    make_resource_app(
        "direct expenses",
        "direct-expense",
        "direct-expenses",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["direct-expenses"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_VENDOR,
    ),
    name="direct-expenses",
)

# Accounting
app.add_typer(
    make_resource_app(
        "journal entries",
        "journal-entry",
        "journal-entries",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["journal-entries"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_ALL_PARTIES | {"adjusting_entry"},
    ),
    name="journal-entries",
)
app.add_typer(statistical_journals_app, name="statistical-journals")
app.add_typer(
    make_resource_app(
        "bank transfers", "bank-transfer", "bank-transfers", has_number=True, extra_filters=ROUTE_TO_EXTRA_FILTERS["bank-transfers"], has_default_classifications=True, filters=TXN
    ),
    name="bank-transfers",
)
fixed_assets_app = make_resource_app(
    "fixed assets",
    "fixed-asset",
    "fixed-assets",
    has_number=True,
    has_patch=True,
    has_delete=True,
    delete_archives=True,
    extra_filters=ROUTE_TO_EXTRA_FILTERS["fixed-assets"],
    filters={"search", "status", "company", "customer", "vendor"} | SYNC,
)
add_fixed_asset_commands(fixed_assets_app)
app.add_typer(fixed_assets_app, name="fixed-assets")
app.add_typer(make_resource_app("depreciation books", "depreciation-book", "depreciation-books", has_create=False, has_update=False, filters=UPDATED), name="depreciation-books")

# Entities
customers_app = make_resource_app(
    "customers", "customer", "customers", has_patch=True, has_delete=True, extra_filters=ROUTE_TO_EXTRA_FILTERS["customers"], filters={"search", "status", "company"} | SYNC
)
add_merge_command(customers_app, party="customer")
app.add_typer(customers_app, name="customers")
vendors_app = make_resource_app("vendors", "vendor", "vendors", has_patch=True, has_delete=True, extra_filters=ROUTE_TO_EXTRA_FILTERS["vendors"], filters=TXN)
add_merge_command(vendors_app, party="vendor")
app.add_typer(vendors_app, name="vendors")
app.add_typer(
    make_resource_app(
        "items", "item", "items", has_patch=True, has_delete=True, delete_archives=True, extra_filters=ROUTE_TO_EXTRA_FILTERS["items"], filters={"search", "status"} | SYNC
    ),
    name="items",
)
companies_app = make_resource_app(
    "companies", "company", "companies", has_create=False, has_update=False, extra_filters=ROUTE_TO_EXTRA_FILTERS["companies"], filters={"search"} | SYNC
)
add_company_commands(companies_app)
app.add_typer(companies_app, name="companies")
app.add_typer(
    make_resource_app(
        "classifications", "classification", "classifications", has_patch=True, has_delete=True, extra_filters=ROUTE_TO_EXTRA_FILTERS["classifications"], filters={"search"} | SYNC
    ),
    name="classifications",
)
app.add_typer(classifications_lines_app, name="classifications-lines")  # List-only, with line-specific filters
app.add_typer(
    make_resource_app(
        "custom fields", "custom-field", "custom-fields", has_delete=True, extra_filters=ROUTE_TO_EXTRA_FILTERS["custom-fields"], filters={"search", "company"} | SYNC
    ),
    name="custom-fields",
)
app.add_typer(
    make_resource_app(
        "product tax codes", "product-tax-code", "product-tax-codes", has_delete=True, extra_filters=ROUTE_TO_EXTRA_FILTERS["product-tax-codes"], filters={"search"} | SYNC
    ),
    name="product-tax-codes",
)
app.add_typer(
    make_resource_app(
        "VAT rates",
        "vat-rate",
        "vat-rates",
        has_update=False,
        has_patch=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["vat-rates"],
        collection_actions=(Action("import", "Add the standard VAT rates of each VAT country that the organization does not have yet.", body=ActionBody.NONE),),
        filters=set(),
    ),
    name="vat-rates",
)
app.add_typer(gst_tax_rates_app, name="gst-tax-rates")  # Read-only, with country and treatment filters

# Inventory
app.add_typer(
    make_resource_app(
        "inventory adjustments",
        "inventory-adjustment",
        "inventory-adjustments",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["inventory-adjustments"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN,
    ),
    name="inventory-adjustments",
)
app.add_typer(
    make_resource_app(
        "inventory fulfillments",
        "inventory-fulfillment",
        "inventory-fulfillments",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["inventory-fulfillments"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_CUSTOMER,
    ),
    name="inventory-fulfillments",
)
app.add_typer(
    make_resource_app(
        "inventory receipts",
        "inventory-receipt",
        "inventory-receipts",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["inventory-receipts"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN_VENDOR,
    ),
    name="inventory-receipts",
)
app.add_typer(
    make_resource_app(
        "inventory transfers",
        "inventory-transfer",
        "inventory-transfers",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["inventory-transfers"],
        has_default_classifications=True,
        has_lines=True,
        filters=TXN,
    ),
    name="inventory-transfers",
)
app.add_typer(
    make_resource_app("locations", "location", "locations", has_delete=True, extra_filters=ROUTE_TO_EXTRA_FILTERS["locations"], filters={"search", "company"} | SYNC),
    name="locations",
)
app.add_typer(
    make_resource_app("units of measure", "unit-of-measure", "units-of-measure", extra_filters=ROUTE_TO_EXTRA_FILTERS["units-of-measure"], filters={"search"} | SYNC),
    name="units-of-measure",
)

# Sales and purchasing
quotes_app = make_resource_app(
    "quotes",
    "quote",
    "quotes",
    has_get=False,
    has_create=False,
    has_update=False,
    extra_filters=ROUTE_TO_EXTRA_FILTERS["quotes"],
    filters={"search", "status", "company", "customer"} | SYNC,
    template=QUOTE_TEMPLATE,
)
add_quote_commands(quotes_app)
app.add_typer(quotes_app, name="quotes", cls=QuoteGroup, help="Manage quotes with a CPQ subscription.")
app.add_typer(
    make_resource_app(
        "ownership recognitions",
        "ownership-recognition",
        "ownership-recognitions",
        has_number=True,
        has_attachments=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["ownership-recognitions"],
        has_default_classifications=True,
        actions=(Action("reverse", "Reverse a posted ownership recognition that no receipt or bill used. The file can set a reason."),),
        filters=TXN_VENDOR,
    ),
    name="ownership-recognitions",
)
app.add_typer(
    make_resource_app(
        "projects",
        "project",
        "projects",
        has_create=False,
        has_update=False,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["projects"],
        filters={"search", "status", "customer", "ordering"},
    ),
    name="projects",
)
app.add_typer(
    make_resource_app(
        "contract templates",
        "contract-template",
        "contract-templates",
        has_create=False,
        has_update=False,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["contract-templates"],
        filters={"ordering"},
    ),
    name="contract-templates",
)

# Amortization, allocations and asset setup
app.add_typer(
    make_resource_app(
        "amortizable assets",
        "amortizable-asset",
        "amortizable-assets",
        has_number=True,
        has_delete=True,
        delete_archives=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["amortizable-assets"],
        actions=(Action("terminate", "Stop the amortization schedule of a posted asset. The file can set terminate_from (YYYY-MM-DD); omit it to stop from today."),),
        filters={"search", "status", "start_date", "end_date", "company", "customer", "vendor", "ordering"},
    ),
    name="amortizable-assets",
)
app.add_typer(
    make_resource_app(
        "amortizations",
        "amortization",
        "amortizations",
        has_number=True,
        has_create=False,
        has_update=False,
        has_delete=True,
        delete_archives=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["amortizations"],
        filters={"search", "status", "start_date", "end_date", "company", "customer", "vendor", "ordering"},
    ),
    name="amortizations",
)
app.add_typer(
    make_resource_app(
        "allocation schedules",
        "allocation-schedule",
        "allocation-schedules",
        extra_filters=ROUTE_TO_EXTRA_FILTERS["allocation-schedules"],
        actions=(Action("run", "Post the allocation journal for one period. The file sets period_start_date and period_end_date (YYYY-MM-DD).", body=ActionBody.REQUIRED),),
        filters={"search", "company", "ordering"},
    ),
    name="allocation-schedules",
)
app.add_typer(
    make_resource_app(
        "accrual templates",
        "accrual-template",
        "accrual-templates",
        has_create=False,
        has_update=False,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["accrual-templates"],
        filters={"search", "company", "ordering"},
    ),
    name="accrual-templates",
)
app.add_typer(
    make_resource_app(
        "fixed asset classes", "fixed-asset-class", "fixed-asset-classes", extra_filters=ROUTE_TO_EXTRA_FILTERS["fixed-asset-classes"], filters={"search", "company"}
    ),
    name="fixed-asset-classes",
)
app.add_typer(
    make_resource_app("books", "book", "books", has_create=False, has_update=False, extra_filters=ROUTE_TO_EXTRA_FILTERS["books"], filters={"search", "ordering"}), name="books"
)

# Tax
app.add_typer(
    make_resource_app("nexuses", "nexus", "nexuses", has_update=False, has_patch=True, extra_filters=ROUTE_TO_EXTRA_FILTERS["nexuses"], filters={"search"}), name="nexuses"
)
app.add_typer(
    make_resource_app(
        "withholding tax rates",
        "withholding-tax-rate",
        "withholding-tax-rates",
        has_create=False,
        has_update=False,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["withholding-tax-rates"],
        filters=set(),
    ),
    name="withholding-tax-rates",
)
app.add_typer(
    make_resource_app(
        "withholding tax remittances",
        "withholding-tax-remittance",
        "withholding-tax-remittances",
        has_number=True,
        has_update=False,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["withholding-tax-remittances"],
        has_default_classifications=True,
        filters=TXN,
    ),
    name="withholding-tax-remittances",
)

# Setup lists
app.add_typer(make_resource_app("terms", "term", "terms", extra_filters=ROUTE_TO_EXTRA_FILTERS["terms"], filters={"search", "status", "ordering"}), name="terms")
app.add_typer(
    make_resource_app(
        "payment methods",
        "payment-method",
        "payment-methods",
        has_create=False,
        has_update=False,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["payment-methods"],
        filters={"search", "status", "ordering"},
    ),
    name="payment-methods",
)
app.add_typer(
    make_resource_app(
        "paper check templates",
        "paper-check-template",
        "paper-check-templates",
        has_create=False,
        has_update=False,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["paper-check-templates"],
        filters={"ordering"},
    ),
    name="paper-check-templates",
)
app.add_typer(
    make_resource_app(
        "currencies",
        "currency",
        "currencies",
        has_get=False,
        has_create=False,
        has_update=False,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["currencies"],
        actions=(
            Action(
                "toggle",
                "Turn a transaction currency on when it is off, or off when it is on, for every company.",
                method="PUT",
                body=ActionBody.NONE,
                key_help="Currency code, e.g. EUR",
            ),
        ),
        filters={"search"},
    ),
    name="currencies",
)
app.add_typer(
    make_resource_app(
        "exchange rates",
        "exchange-rate",
        "exchange_rates",
        has_get=False,
        has_create=False,
        has_update=False,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["exchange_rates"],
        filters={"start_date", "end_date"},
    ),
    name="exchange-rates",
)
app.add_typer(
    make_resource_app("period locks", "period-lock", "period-locks", has_get=False, has_create=False, has_update=False, filters={"company", "start_date", "end_date"}),
    name="period-locks",
)

# Recurring
recurring_app = typer.Typer(help="Manage recurring records", no_args_is_help=True, cls=HelpfulGroup)
RECURRING_FILTERS = {"search", "status", "company"} | SYNC
recurring_app.add_typer(
    make_resource_app(
        "recurring invoices",
        "recurring-invoice",
        "recurring/invoices",
        has_delete=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["recurring/invoices"],
        has_default_classifications=True,
        filters=RECURRING_FILTERS,
    ),
    name="invoices",
)
recurring_app.add_typer(
    make_resource_app(
        "recurring bills",
        "recurring-bill",
        "recurring/bills",
        has_delete=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["recurring/bills"],
        has_default_classifications=True,
        filters=RECURRING_FILTERS,
    ),
    name="bills",
)
recurring_app.add_typer(
    make_resource_app(
        "recurring journal entries",
        "recurring-journal-entry",
        "recurring/journal-entries",
        has_delete=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["recurring/journal-entries"],
        has_default_classifications=True,
        filters=RECURRING_FILTERS,
    ),
    name="journal-entries",
)
app.add_typer(recurring_app, name="recurring")

# Other
# Contracts name their status filter `status`, not `record_status`.
contracts_app = make_resource_app(
    "contracts",
    "contract",
    "contracts",
    has_patch=True,
    extra_filters=ROUTE_TO_EXTRA_FILTERS["contracts"],
    has_default_classifications=True,
    filters=TXN_CUSTOMER,
    status_param="status",
)
add_contract_commands(contracts_app)
app.add_typer(contracts_app, name="contracts")
app.add_typer(make_resource_app("budgets", "budget", "budgets", has_create=False, has_update=False, filters={"search", "status", "company", "ordering"}), name="budgets")
workflows_app = make_resource_app(
    "workflows", "workflow", "workflows", has_create=False, has_update=False, extra_filters=ROUTE_TO_EXTRA_FILTERS["workflows"], filters={"search", "company", "ordering"}
)
add_workflow_commands(workflows_app)
workflows_app.add_typer(make_resource_app("workflow approvers", "workflow-approver", "workflows/approvers", has_create=False, has_update=False, filters=set()), name="approvers")
app.add_typer(workflows_app, name="workflows")
app.add_typer(
    make_resource_app(
        "intercompany journal entries",
        "intercompany-journal-entry",
        "intercompany-journal-entries",
        has_number=True,
        has_post=True,
        extra_filters=ROUTE_TO_EXTRA_FILTERS["intercompany-journal-entries"],
        filters=TXN,
        template=IJE_TEMPLATE,
        checks=IJE_CHECKS,
        online_checks=IJE_ONLINE_EXTRA_CHECKS,
    ),
    name="intercompany-journal-entries",
)
paper_checks_app = make_resource_app(
    "paper checks",
    "paper-check",
    "paper-checks",
    has_create=False,
    has_update=False,
    has_delete=True,
    delete_archives=True,
    extra_filters=ROUTE_TO_EXTRA_FILTERS["paper-checks"],
    filters=(TXN_ALL_PARTIES - UPDATED),
)
add_paper_check_commands(paper_checks_app)
app.add_typer(paper_checks_app, name="paper-checks")
inbox_app = make_resource_app("inbox items", "inbox-item", "inbox", has_get=False, has_create=False, has_update=False, filters={"search"})
add_inbox_commands(inbox_app)
app.add_typer(inbox_app, name="inbox")
app.add_typer(bank_match_app, name="bank-match")
app.add_typer(bank_connections_app, name="bank-connections")
app.add_typer(export_jobs_app, name="export-jobs")
app.add_typer(intercompany_bill_jobs_app, name="intercompany-bill-jobs")
app.add_typer(webhooks_app, name="webhooks")
app.add_typer(taxes_app, name="taxes")
app.add_typer(withholding_tax_app, name="withholding-tax")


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
    result = run_login_flow(api_url=url)
    store_api_key(result["api_key"])
    config.organization_id = result["organization_id"]
    config.user_email = result["user_email"]
    config.save()
    typer.echo(f"Logged in as {result['user_email']} (org {result['organization_id']}).")


@auth_app.command()
def logout():
    """Log out and clear stored credentials."""
    clear_credentials()
    typer.echo("Logged out.")


@auth_app.command()
def status():
    """Show current authentication status."""
    env_key = os.environ.get("X_API_KEY")
    if env_key:
        typer.echo("Authenticated via X_API_KEY environment variable")
        return
    api_key = load_api_key()
    if not api_key:
        typer.echo("Not logged in. Run: dualentry auth login")
        raise typer.Exit(code=1)
    config = Config()
    typer.echo(f"API URL: {config.api_url}")
    if config.user_email:
        typer.echo(f"User: {config.user_email}")
    if config.organization_id:
        typer.echo(f"Organization: {config.organization_id}")
    typer.echo("Authenticated via API key")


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
    env_key = os.environ.get("X_API_KEY")
    api_key = env_key or load_api_key()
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
