# Changelog

## [Unreleased]

- Add `intercompany-bill-jobs` commands (`create`, `post-bills`, `list`, `get`, `wait`) to create bills from intercompany invoices and post draft bills in bulk. `get` and `wait` show the message of each skipped or failed invoice or bill
- Review quote signatures and void reasons, download the original PDF for a send or the signed PDF with its certificate, and resend links to active signers.
- Look up quotes by number or `QT-` ID and review billing totals, service periods and signing order. Add a quote template, submission, email and PDF options, and `--display-options` on create, update and patch.
- Fix the install script, which failed with a 404 because it requested a file that releases no longer include. It now installs the CLI files to `/usr/local/lib/dualentry` and links `/usr/local/bin/dualentry` to them. Set `INSTALL_DIR` and `LIB_DIR` to use other directories. To upgrade, run the script again
- Add commands for inventory adjustments, fulfillments, receipts and transfers, locations, units of measure, quotes, ownership recognitions, projects, contract templates, amortizable assets, amortizations, allocation schedules, accrual templates, fixed asset classes, books, nexuses, withholding tax rates and remittances, terms, payment methods and paper check templates. Each offers the operations its API route has, for example `quotes list|get|create|update|patch` and `books list|get`
- Add `currencies list`, `exchange-rates list` and `period-locks list`. `exchange-rates list` needs `--base-currency`, `--transaction-currency`, and `--effective-date` or both `--start-date` and `--end-date`
- Add `workflows approvers list|get`
- Add `vat-rates create` and `vat-rates patch`
- Add `add-attachments` to customer credits, customer payments, vendor credits, vendor prepayments and vendor prepayment applications
- Add `lines <number>` to the 21 transaction types whose API lists the lines of one record, such as `invoices lines 318 --all`
- Add `customers merge` and `vendors merge`. `--target` names the record that stays and `--source` each duplicate; `--file` can hold `field_sources` and `custom_field_sources`. A merge cannot be undone
- Add `contracts preview-schedule --file contract.json`, with `--include-tax`, to preview the billing and revenue schedules without saving the contract
- Add `contracts milestones list|complete` and `contracts terminations list|get|create|delete`. `delete` archives the termination and reverses its entries
- Add `companies payment-instructions <company id>`, `export-jobs latest`, `bank-match populate`, `taxes calculate --file` and `withholding-tax open-items --company <id>`
- Fix the `--all` resume hint of `contracts change-orders list`, which put the contract ID before the subcommand
- `lines` shows a table of the line fields that matter for each record type: description, item, location, account, the document a payment applies to, quantity, rate, debit, credit, value and amount. A column shows only when a line on the page has a value in it. `--format json` still returns every field
- Add `invoices pdf` and `customer-credits pdf`, which save the record PDF to the file that `--output` names
- Add `invoices send`, `quotes send`, `amortizable-assets terminate`, `ownership-recognitions reverse` and `allocation-schedules run`. `--file` holds the request body; `allocation-schedules run` requires it, and the others send `{}` without it
- Add `currencies toggle <code>`, which turns a transaction currency on or off, and `vat-rates import`, which adds the standard VAT rates that the organization does not have yet
- Resources that have their own status filter next to the record status name it: `amortizable-assets list --asset-status`, `ownership-recognitions list --recognition-status` and `projects list --project-status`
- `list` commands accept every filter the API offers for them, for example `invoices list --transaction-currency USD --payment-status paid`, `vendors list --is-1099-eligible true` and `accounts list --company 3`. ID filters take comma-separated values, other list filters repeat the flag, and true/false filters take `true` or `false`. Run `<command> list --help` to see the filters of a resource
- `fixed-assets list --asset-status` filters by asset status (for example `disposed`); `--status` still filters by record status
- `recurring invoices|bills|journal-entries list` accept `--status`, and `custom-fields list` accepts `--company`
- `create` on transactions, recurring records and contracts accepts `--apply-default-classifications false` to store the line classifications in the file as they are
- Add `gst-tax-rates` commands (`list`, `get`) to look up the `gst_tax_rate_id` for line items, filterable by `--country`, `--treatment`, `--active/--inactive`, and `--updated-after/--updated-before`. Rates show as percentages, with the component split for rates such as CGST + SGST
- Add `webhooks` commands (`topics`, `list`, `get`, `create`, `update`, `delete`, `deliveries`) to manage webhooks and read their delivery history. `create` shows the signing secret once, and warns when a webhook has no topics
- Add `classifications-lines list` to list classification values across all classifications, filterable by `--classification`, `--id`, `--name`, and `--active/--inactive`
- Fix `statistical-journals list` sending comma-separated ID filters (`--number`, `--account-id`, `--line-account-id`) in a form the API could not read
- Comma-separated ID filters now reject an empty value instead of silently listing every row, and can be repeated (`--id 1,2 --id 3`)
- The `list --all` resume hint now repeats every filter of commands with their own filters, and shell-quotes values with spaces
- Add `add-attachments` to the 13 transaction types whose API accepts file uploads, and `replace-attachments` to invoices. Files are checked against the 10 MiB limit before anything is sent
- Fix attachment uploads failing with "Idempotency-Key is only supported on JSON requests". Uploads are sent without the key and retried only after a 429, so a retry cannot attach files twice
- `statistical-journals add-attachments` now checks the 10 MiB limit before uploading, rejects folders, and rejects prefixes other than `SJ-`
- `journal-entries list --adjusting-entry true|false` returns only adjusting entries, or only regular ones
- `list` commands accept `--ordering`, `--updated-after` and `--updated-before` wherever the API supports them, so incremental syncs can pin their sort order and fetch only records changed since the last run. Timestamps must include a timezone
- Add `patch` to invoices, bills, customer payments, customer credits, customer prepayments, customer prepayment applications, vendor payments, customers, vendors, items, classifications, contracts and fixed assets. Unlike `update`, it changes only the fields in the file
- Add `delete` to customers, vendors and classifications, and `delete` (archive) to items, fixed assets and paper checks
- Add `accounts create`
- Add `contracts usage list|upsert` and `contracts change-orders list|get|create|update`
- Add `workflows execution-states list|get|actions`, `workflows actions`, `workflows roles` and `workflows versions`
- Add `paper-checks print-now`, `print-later` and `print-batch`; `--pdf FILE` saves the printed checks
- Add `inbox transactions list|get` and `inbox records list|get`
- Add `fixed-assets schedule` to show a fixed asset's depreciation schedule in one book
- `intercompany-journal-entries validate --online` no longer reports "Company IDs not accessible" for companies past the first 100 in an organization
- Validation errors name the API `error_code` when the API returns one, e.g. `adjusting_entry_permission_required`
- The ID column and record headers show the record code from the API (e.g. `INV-2026-0042`) when the organization numbers its records, matching the web app. Records without a code still show the prefixed ID (e.g. `IN-135934`)
- Line-item tables label the quantity column Quantity
- Update the CLI greeting logo to DualEntry
- Add `export-jobs` commands (`create`, `list`, `get`, `wait`) for on-demand destination data refreshes via the public API
- Fix `dualentry --install-completion` and `--show-completion` failing with "Shell detection not implemented for 'posix'" in the released binaries

## [0.1.18] - 2026-09-01


## [0.1.17] - 2026-04-15


## [0.1.16] - 2026-04-14


## [0.1.15] - 2026-04-14


## [0.1.14] - 2026-04-14


## [0.1.13] - 2026-04-14


## [0.1.12] - 2026-04-14


## [0.1.11] - 2026-04-10


## [0.1.10] - 2026-04-09


## [0.1.1] - 2026-04-09


## [0.1.7] - 2026-04-01

- Added CONTRIBUTING.md with contribution guidelines
- Updated README with contribution section
- CLI refactoring and code improvements

## [0.1.0] - 2026-03-31

- OAuth browser login with API key storage in system keychain
- List, get, create, and update for all transaction types
- Table and JSON output formats
- Pagination, search, and date/status filtering
- Homebrew tap and install script distribution
