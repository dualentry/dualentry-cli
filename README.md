<p align="center">
  <img src="assets/icon.svg" alt="DualEntry" width="80">
</p>

# DualEntry CLI

**Automate your accounting workflows from the command line.**

The DualEntry CLI brings the full power of the DualEntry API to your terminal. Create invoices, sync transactions, and manage your books: all without leaving your workflow.

## Why DualEntry CLI?

- **Scriptable accounting** — Automate repetitive tasks like invoice creation, payment reconciliation, and monthly closes
- **CI/CD ready** — Integrate financial operations into your deployment pipelines
- **Secure by default** — OAuth authentication with credentials stored in your system keychain
- **Works everywhere** — macOS, Linux, and Windows support

## Quick Start

### Install

```bash
brew install dualentry/tap/dualentry
```

Or with uv:

```bash
uv tool install git+https://github.com/dualentry/dualentry-cli.git
```

Or via the install script:

```bash
curl -fsSL https://raw.githubusercontent.com/dualentry/dualentry-cli/main/install.sh | sh
```

The script installs the CLI files to `/usr/local/lib/dualentry` and links `/usr/local/bin/dualentry` to the executable there. Keep the whole folder: the executable needs the files next to it. To upgrade, run the script again.

To install without `sudo`, set `INSTALL_DIR` to a folder you own that is on your `PATH`. The files go to a `lib` folder next to it, or to `LIB_DIR` if you set it:

```bash
curl -fsSL https://raw.githubusercontent.com/dualentry/dualentry-cli/main/install.sh | INSTALL_DIR="$HOME/.local/bin" sh
```

To uninstall, remove the link and the folder:

```bash
sudo rm -rf /usr/local/bin/dualentry /usr/local/lib/dualentry
```

### Authenticate

```bash
dualentry auth login
```

This opens your browser for secure authentication. That's it—you're ready to go.

### Your first command

```bash
dualentry invoices list
```

## Common Workflows

### Create and send an invoice

```bash
dualentry invoices create --file invoice.json
```

### Create, review, and send a quote

Quotes require a CPQ subscription. Start with a draft and edit the IDs, dates, lines and recipients in the template. In this example the quote number is `12` and its ID in `quotes list` is `QT-45`. Use either reference with `get`, `update`, `patch`, `submit` or `send`. Use `list --code` to look up a company-specific quote code.

```bash
dualentry quotes template --output quote.json
# Edit quote.json before creating the draft.
dualentry quotes create --file quote.json
dualentry quotes list --status draft --company 1 --customer 7 --valid-until-from 2026-12-01
dualentry quotes update QT-45 --file revised.json
dualentry quotes patch 12 --display-options '{"headline_total":"annual","total_rows":["one_time","tcv"],"year_by_year":true}'
dualentry quotes get QT-45
dualentry quotes submit 12
dualentry quotes list --status posted
# Once approved, queue the email and any signing requests.
dualentry quotes send 12
```

- `create` and `update` accept a full JSON quote. Set `record_status` to `"draft"` to save it or `"posted"` (the default) to submit it for approval. Use `patch` for partial edits. Supplying `items` or `recipients` replaces that list, so include each entry to keep with its `id`.
- For recurring items, set `billing_frequency`, `billing_interval` and the `rate` per billing period. Use `billing_start_date` and `billing_end_date` to override contract dates. For ramp pricing, give consecutive segments of the same item a shared `ramp_group_id` UUID and a fixed contract end.
- To choose who signs first, set `signing_order` on each signer in `recipients`, starting at 1. To invite everyone at once, set `"enforce_signing_order": false` on the quote.
- In the file, use `document_headline_total`, `document_total_rows` and `document_year_by_year`. On `create`, `update` and `patch`, `--display-options` overrides just the corresponding fields you specify.
- `get` shows service periods, totals by billing frequency, MRR, ARR, total contract value (or “Ongoing”), yearly totals and signing order. Use `-o json` to inspect all saved fields.
- `send` uses the organization's email settings by default. DualEntry generates the PDF for signing. For quotes without signers, `--pdf quote.pdf` supplies your own PDF. Use `--no-pdf` to omit the attachment.

### Track quote signatures and download PDFs

Use a quote number or the ID from `quotes list`. Viewing signatures and downloading PDFs require quote view access. Add `-o json` to `signing` or `sent-pdfs` for the full API response.

```bash
dualentry quotes signing 12
dualentry quotes sent-pdfs QT-45
# Use the ID of the send you want from the list, for example 47.
dualentry quotes sent-pdf 12 47 --output original.pdf
# Once the signed PDF is available, download it with the signature certificate.
dualentry quotes signed-pdf 12 --output signed.pdf
```

`signing` shows each signer's progress, past signatures and why any were voided. `sent-pdfs` lists saved copies newest first. Each ID identifies the PDF sent at that time, even if the quote has since changed.

To email a reminder, run `dualentry quotes resend-link 12`. You need quote edit access and the quote must be out for signature. For ordered signatures, only the current signer gets an email. Otherwise, each active signer gets their own email. Earlier links stay valid.

### Export transactions for a date range

```bash
dualentry journal-entries list --start-date 2025-01-01 --end-date 2025-03-31 --format json
```

### Narrow a list with the API's filters

```bash
# Each list command offers the filters of its API route; see them with --help
dualentry invoices list --help

# ID filters take comma-separated values; other list filters repeat the flag
dualentry invoices list --company 3 --transaction-currency USD --transaction-currency EUR --format json
```

### Attach a receipt to a bill

```bash
# Pass the record number from the # column; repeat -f for several files (10 MiB max each)
dualentry bills add-attachments 1042 -f receipt.pdf -f approval.eml

# Invoices can also swap out every attachment at once
dualentry invoices replace-attachments 318 -f signed-invoice.pdf
```

### Send an invoice and save its PDF

```bash
# send.json can set to_emails, cc_emails, bcc_emails, subject and message; omit --file to use the defaults
dualentry invoices send 318 --file send.json
dualentry invoices pdf 318 --output invoice-318.pdf
```

### Automate in CI/CD

Set `X_API_KEY` in your environment for non-interactive authentication:

```bash
export X_API_KEY=your_api_key
dualentry bills list --status posted --format json
```

### Request a destination data export and wait for it

```bash
# Kick off an off-cycle Snowflake (or other destination) refresh
dualentry export-jobs create --format json

# Poll until completed or failed (exit 1 on failure / timeout)
dualentry export-jobs wait 42 --interval 10 --timeout 1800
```

### Create bills from intercompany invoices in bulk

```bash
# Pass the internal_id of each invoice (not its number); add --post to also post the bills
dualentry intercompany-bill-jobs create --invoice-id 101,102

# Poll until the job finishes and show the result of each invoice (exit 1 if one failed)
dualentry intercompany-bill-jobs wait 42

# Post draft bills
dualentry intercompany-bill-jobs post-bills --bill-id 201,202
```

### Send events to your endpoint with a webhook

```bash
# See what you can subscribe to
dualentry webhooks topics

# Register an endpoint; save the signing secret it prints, it is shown only once
dualentry webhooks create --url https://hooks.example.com/dualentry -t core.classification/created -t core.account/created

# Check what was delivered, and re-enable a webhook that was auto-disabled after failures
dualentry webhooks deliveries 3f2b8c1e-9a4d-4e6f-8b7a-1c2d3e4f5a6b
dualentry webhooks update 3f2b8c1e-9a4d-4e6f-8b7a-1c2d3e4f5a6b --active
```

## Available Resources

| Category | Resources |
|----------|-----------|
| **Receivables** | Invoices, Quotes, Sales Orders, Customer Payments, Credits, Deposits |
| **Payables** | Bills, Intercompany Bill Jobs, Purchase Orders, Vendor Payments, Credits, Refunds |
| **Accounting** | Journal Entries, Bank Transfers, Fixed Assets, Depreciation, Amortizable Assets, Amortizations, Allocation Schedules, Accrual Templates, Books, Period Locks, Currencies, Exchange Rates |
| **Inventory** | Inventory Adjustments, Fulfillments, Receipts, Transfers, Ownership Recognitions |
| **Master Data** | Customers, Vendors, Items, Accounts, Classifications, Classification Lines, Locations, Units of Measure, Projects, Terms, Payment Methods, Fixed Asset Classes, Paper Check Templates |
| **Tax** | VAT Rates, GST Tax Rates, Product Tax Codes, Nexuses, Withholding Tax Rates, Withholding Tax Remittances, Withholding Tax Open Items, Tax Calculation |
| **Automation** | Recurring Invoices, Recurring Bills, Workflows, Contracts, Contract Templates |
| **Close Management** | Bank Match |
| **Bank Feeds** | Bank Connections |
| **Developers** | Export Jobs (destination data refresh), Webhooks |

Most resources support `list`, `get`, `create`, and `update`; some (e.g. Bank Connections, Bank Match) expose a different verb set — see `--help`.
Export jobs support `create`, `list`, `get`, and `wait` (poll until finished). Intercompany bill jobs also support `post-bills`.
Transactions that accept files support `add-attachments` (see `dualentry <resource> --help`); invoices also support `replace-attachments`.
Where the API allows partial updates, `patch` changes only the fields in the file, while `update` replaces the record.
Transactions with many lines support `lines <number>`, which pages through the lines of one record. Invoices and customer credits support `pdf <number> --output FILE`.
Some resources add their own actions, such as `invoices send`, `quotes send`, `allocation-schedules run`, `currencies toggle` and `vat-rates import`; see `--help`.

For incremental syncs, list commands take `--ordering` and `--updated-after` / `--updated-before` where the API supports them:

```bash
dualentry invoices list --all --ordering updated_at --updated-after 2026-11-01T00:00:00Z --format json
```

## Output Formats

```bash
# Human-readable (default)
dualentry invoices list

# JSON for scripting
dualentry invoices list --format json

# Fetch all pages
dualentry invoices list --all
```

## Configuration

```bash
dualentry config show
```

**Environment variables** (override config file):

| Variable | Description |
|----------|-------------|
| `DUALENTRY_API_URL` | API base URL (overrides config) |
| `X_API_KEY` | API key (skips OAuth) |

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) (recommended) or [pipx](https://pipx.pypa.io/)

## Upgrade

```bash
uv tool upgrade dualentry-cli
```

## Development

### Setup

```bash
uv sync --dev
uv run pre-commit install
```

### Linting

```bash
uv run ruff check .
uv run ruff format --check .
```

### Tests

```bash
uv run pytest
```

With coverage:

```bash
uv run pytest --cov=dualentry_cli --cov-report=term-missing
```

## Documentation

- [API Reference](https://docs.dualentry.com/api)
- [Authentication Guide](https://docs.dualentry.com/cli/auth)
- [Webhook Integration](https://docs.dualentry.com/webhooks)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, testing, and release instructions.

## Support

- [GitHub Issues](https://github.com/dualentry/dualentry-cli/issues)
- Enterprise support: support@dualentry.com

---

Built by [DualEntry](https://dualentry.com) — Modern accounting infrastructure for developers.
