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

### Quote, submit, and send

Quotes need the CPQ subscription. On recurring lines, `rate` is the price per billing period.

```bash
dualentry quotes template --output quote.json      # edit it, then:
dualentry quotes create --file quote.json          # "draft" saves; "posted" submits for approval
dualentry quotes update 12 --display-options '{"headline_total": "annual", "year_by_year": true}'
dualentry quotes submit 12
dualentry quotes list --approval-status approved
dualentry quotes get QT-45                         # lines, recipients, totals (MRR, ARR, TCV, per year)
dualentry quotes send 12 --pdf quote-12.pdf        # or --no-pdf
```

Approvers approve or reject quotes in DualEntry. The API does not render quote PDFs, so `send` attaches a PDF you downloaded from DualEntry, or sends without one.

### Export transactions for a date range

```bash
dualentry journal-entries list --start-date 2025-01-01 --end-date 2025-03-31 --format json
```

### Attach a receipt to a bill

```bash
# Pass the record number from the # column; repeat -f for several files (10 MiB max each)
dualentry bills add-attachments 1042 -f receipt.pdf -f approval.eml

# Invoices can also swap out every attachment at once
dualentry invoices replace-attachments 318 -f signed-invoice.pdf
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
| **Receivables** | Quotes, Invoices, Sales Orders, Customer Payments, Credits, Deposits |
| **Payables** | Bills, Purchase Orders, Vendor Payments, Credits, Refunds |
| **Accounting** | Journal Entries, Bank Transfers, Fixed Assets, Depreciation |
| **Master Data** | Customers, Vendors, Items, Accounts, Classifications, Classification Lines |
| **Tax** | VAT Rates, GST Tax Rates, Product Tax Codes |
| **Automation** | Recurring Invoices, Recurring Bills, Workflows, Contracts |
| **Close Management** | Bank Match |
| **Bank Feeds** | Bank Connections |
| **Developers** | Export Jobs (destination data refresh), Webhooks |

Most resources support `list`, `get`, `create`, and `update`; some (e.g. Bank Connections, Bank Match) expose a different verb set — see `--help`.
Export jobs support `create`, `list`, `get`, and `wait` (poll until finished).
Transactions that accept files support `add-attachments` (see `dualentry <resource> --help`); invoices also support `replace-attachments`.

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
