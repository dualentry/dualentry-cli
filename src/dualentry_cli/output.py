"""Output formatting for DualEntry CLI."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, NamedTuple, NotRequired, TypedDict

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

if TYPE_CHECKING:
    from collections.abc import Callable

console = Console()

# Resource name → display prefix (e.g. "invoice" → "IN")
_RECORD_PREFIX: dict[str, str] = {
    "invoice": "IN",
    "bill": "BI",
    "sales-order": "SO",
    "purchase-order": "PO",
    "customer-payment": "CP",
    "customer-credit": "CC",
    "customer-prepayment": "CPP",
    "customer-prepayment-application": "CPA",
    "customer-deposit": "CD",
    "customer-refund": "CR",
    "cash-sale": "CS",
    "direct-expense": "DE",
    "vendor-payment": "VP",
    "vendor-credit": "VC",
    "vendor-prepayment": "VPP",
    "vendor-prepayment-application": "VPA",
    "vendor-refund": "VR",
    "journal-entry": "JE",
    "intercompany-journal-entry": "IJE",
    "bank-transfer": "BT",
    "fixed-asset": "FA",
    "quote": "QT",
    "statistical-journal": "SJ",
}

# Resources whose prefixed display ID wraps the record number (SJ-3 is number 3).
# Every other prefix wraps the internal ID, which record URLs do not accept.
_NUMBER_PREFIXED: frozenset[str] = frozenset({"statistical-journal"})


def _fmt_id(record_id, resource: str = "") -> str:
    """Format a record ID with its prefix, e.g. 135934 → IN-135934 (matches UI display)."""
    if record_id is None:
        return "-"
    prefix = _RECORD_PREFIX.get(resource, "")
    if prefix:
        return f"{prefix}-{record_id}"
    return str(record_id)


def _display_id(record: dict, resource: str) -> str:
    """Show the record's API `code` when the organization allocates one, else the prefixed internal ID."""
    code = (record.get("code") or "").strip()
    if code:
        return code
    return _fmt_id(record.get("internal_id"), resource)


def format_output(data: dict, resource: str = "generic", fmt: str = "human") -> None:
    if fmt == "json":
        print(json.dumps(data, indent=2))
        return

    if "items" in data and "count" in data:
        _print_list(data, resource)
        return

    _print_detail(data, resource)


def _file_size(size: int) -> str:
    for unit in ("B", "KiB"):
        if size < 1024:
            return f"{size:g} {unit}"
        size /= 1024
    return f"{size:.1f} MiB"


def print_attachments(record: dict, *, label: str) -> None:
    """Show a record's attachments after an upload, rather than the whole record."""
    attachments = record.get("attachments") or []
    table = Table(title=f"Attachments on {label}", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("File", style="bold")
    table.add_column("Size", justify="right")
    for a in attachments:
        table.add_row(str(a.get("id", "-")), a.get("file_name") or "-", _file_size(a["file_size"]) if a.get("file_size") is not None else "-")
    console.print(table)
    console.print(f"{len(attachments)} attachment{'s' if len(attachments) != 1 else ''}")


# ── Dispatcher ───────────────────────────────────────────────────────

# Map resource types to (list_fn, detail_fn)
_FORMATTERS: dict[str, tuple] = {}


def _register(resource: str, list_fn, detail_fn):
    _FORMATTERS[resource] = (list_fn, detail_fn)


def _print_list(data: dict, resource: str) -> None:
    items = data["items"]
    if not items:
        console.print("No results.")
        return

    list_fn = _FORMATTERS.get(resource, (None, None))[0]
    if list_fn:
        list_fn(items)
    else:
        _print_generic_list(items)

    if "count" in data:
        console.print(f"\n[dim]Showing {len(items)} of {data['count']}[/dim]")


def _warn_truncated_lines(record: dict) -> None:
    if not record.get("has_more_lines"):
        return
    shown = len(record.get("items") or [])
    total = record.get("lines_count")
    if isinstance(total, int) and total > shown:
        msg = f"Warning: showing {shown} of {total} lines. The API caps inline lines at 100."
    else:
        msg = f"Warning: showing {shown} lines. The API omitted the rest."
    console.print(f"\n[yellow]{msg}[/yellow]")


def _print_detail(data: dict, resource: str) -> None:
    detail_fn = _FORMATTERS.get(resource, (None, None))[1]
    if detail_fn:
        detail_fn(data)
    else:
        _print_generic_detail(data)
    _warn_truncated_lines(data)


# ── Shared: Transaction list (records with #, Date, Counterparty, Amount) ──


def _transaction_list(
    items: list[dict],
    title: str,
    counterparty_label: str,
    counterparty_field: str,
    *,
    show_due_date: bool = False,
    show_paid: bool = False,
    show_remaining: bool = False,
    show_memo: bool = False,
    resource: str = "",
):
    table = Table(title=title, show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("#", style="bold", justify="right")
    table.add_column("Date", justify="center")
    table.add_column("Company")
    table.add_column(counterparty_label, min_width=16)
    if show_due_date:
        table.add_column("Due Date", justify="center")
    if show_memo:
        table.add_column("Memo", max_width=20)
    table.add_column("Currency", justify="center")
    table.add_column("Amount", justify="right", style="bold")
    if show_paid:
        table.add_column("Paid", justify="right")
        table.add_column("Due", justify="right")
    if show_remaining:
        table.add_column("Remaining", justify="right")
    table.add_column("Status")

    for r in items:
        currency = r.get("currency_iso_4217_code", "")
        row = [
            _display_id(r, resource),
            str(r.get("number", "")),
            r.get("date", "-"),
            r.get("company_name", "-"),
            r.get(counterparty_field) or "-",
        ]
        if show_due_date:
            row.append(r.get("due_date") or "-")
        if show_memo:
            memo = r.get("memo", "") or ""
            row.append(memo[:20] + ("..." if len(memo) > 20 else ""))
        row.append(currency)
        row.append(_money(r.get("amount"), currency))
        if show_paid:
            row.append(_money(r.get("paid_total"), currency))
            row.append(_money(r.get("amount_due"), currency))
        if show_remaining:
            row.append(_money(r.get("remaining_amount"), currency))
        row.append(_status_badge(r.get("record_status", "")))

        table.add_row(*row)

    console.print(table)


# ── Shared: Transaction detail (records with line items, totals) ─────


def _transaction_detail(
    record: dict,
    record_type: str,
    counterparty_label: str,
    counterparty_field: str,
    *,
    due_color: str = "green",
    resource: str = "",
):
    currency = record.get("currency_iso_4217_code") or record.get("company_currency", "")

    header = Text()
    header.append(record_type.upper(), style="bold")
    header.append(f"  {_display_id(record, resource)}", style="bold cyan")
    status = record.get("record_status", "")
    if status:
        header.append(f"  {status.upper()}", style=_status_color(status))
    console.print(Panel(header, expand=False))

    grid = Table.grid(padding=(0, 4))
    grid.add_column(min_width=30)
    grid.add_column(min_width=30)

    left = Text()
    left.append("Company: ", style="dim")
    left.append(record.get("company_name", "-"), style="bold")

    right = Text()
    right.append(f"{counterparty_label}: ", style="dim")
    right.append(record.get(counterparty_field) or "-", style="bold")
    addr = record.get("bill_to_address", "") or record.get("address", "")
    if addr:
        right.append(f"\n{addr}")

    grid.add_row(left, right)
    console.print(grid)
    console.print()

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    if record.get("number"):
        details.add_row("Number:", str(record["number"]))
    details.add_row("Date:", record.get("date", "-"))
    if record.get("due_date"):
        details.add_row("Due Date:", record["due_date"])
    if record.get("reference_number"):
        details.add_row("Reference:", record["reference_number"])
    if record.get("term_name"):
        details.add_row("Terms:", record["term_name"])
    if record.get("currency_iso_4217_code"):
        details.add_row("Currency:", record["currency_iso_4217_code"])
    console.print(details)
    console.print()

    items = record.get("items", [])
    if items:
        items_table = Table(show_lines=True, title="Line Items")
        items_table.add_column("#", justify="right", style="dim", width=4)
        items_table.add_column("Description", min_width=30)
        items_table.add_column("Quantity", justify="right", width=12)
        items_table.add_column("Rate", justify="right", width=14)
        items_table.add_column("Amount", justify="right", width=14, style="bold")

        for i, item in enumerate(items, 1):
            qty = item.get("quantity", "1")
            rate = item.get("rate", "0")
            amount = _calc_line_amount(qty, rate)
            desc = item.get("memo") or f"Item #{item.get('item_id', i)}"
            items_table.add_row(str(i), desc, _fmt_decimal(qty), _money(rate, currency), _money(amount, currency))

        console.print(items_table)

    console.print()
    totals = Table.grid(padding=(0, 2))
    totals.add_column(min_width=40)
    totals.add_column(justify="right", style="dim", min_width=14)
    totals.add_column(justify="right", min_width=14)

    totals.add_row("", "Total:", _money(record.get("amount"), currency))
    paid = record.get("paid_total")
    if paid and paid != "0.00":
        totals.add_row("", "Paid:", f"-{_money(paid, currency)}")
    amount_due = record.get("amount_due")
    if amount_due is not None:
        totals.add_row("", "─" * 14, "─" * 14)
        totals.add_row("", Text("Amount Due:", style="bold"), Text(_money(amount_due, currency), style=f"bold {due_color}"))
    remaining = record.get("remaining_amount")
    if remaining is not None:
        totals.add_row("", "─" * 14, "─" * 14)
        totals.add_row("", Text("Remaining:", style="bold"), Text(_money(remaining, currency), style="bold"))

    console.print(totals)

    if record.get("memo"):
        console.print(f"\n[dim]Memo:[/dim] {record['memo']}")


# ── Invoice ──────────────────────────────────────────────────────────


def _invoice_list(items):
    _transaction_list(items, "Invoices", "Customer", "customer_name", show_due_date=True, show_paid=True, resource="invoice")


def _invoice_detail(r):
    _transaction_detail(r, "Invoice", "Customer", "customer_name", due_color="green", resource="invoice")


_register("invoice", _invoice_list, _invoice_detail)


# ── Bill ─────────────────────────────────────────────────────────────


def _bill_list(items):
    _transaction_list(items, "Bills", "Vendor", "vendor_name", show_due_date=True, show_paid=True, resource="bill")


def _bill_detail(r):
    _transaction_detail(r, "Bill", "Vendor", "vendor_name", due_color="red", resource="bill")


_register("bill", _bill_list, _bill_detail)


# ── Sales Order ──────────────────────────────────────────────────────


def _sales_order_list(items):
    _transaction_list(items, "Sales Orders", "Customer", "customer_name", resource="sales-order")


def _sales_order_detail(r):
    _transaction_detail(r, "Sales Order", "Customer", "customer_name", resource="sales-order")


_register("sales-order", _sales_order_list, _sales_order_detail)


# ── Purchase Order ───────────────────────────────────────────────────


def _purchase_order_list(items):
    _transaction_list(items, "Purchase Orders", "Vendor", "vendor_name", resource="purchase-order")


def _purchase_order_detail(r):
    _transaction_detail(r, "Purchase Order", "Vendor", "vendor_name", resource="purchase-order")


_register("purchase-order", _purchase_order_list, _purchase_order_detail)


# ── Cash Sale ────────────────────────────────────────────────────────


def _cash_sale_list(items):
    _transaction_list(items, "Cash Sales", "Customer", "customer_name", resource="cash-sale")


def _cash_sale_detail(r):
    _transaction_detail(r, "Cash Sale", "Customer", "customer_name", resource="cash-sale")


_register("cash-sale", _cash_sale_list, _cash_sale_detail)


# ── Direct Expense ───────────────────────────────────────────────────


def _direct_expense_list(items):
    _transaction_list(items, "Direct Expenses", "Vendor", "vendor_name", resource="direct-expense")


def _direct_expense_detail(r):
    _transaction_detail(r, "Direct Expense", "Vendor", "vendor_name", resource="direct-expense")


_register("direct-expense", _direct_expense_list, _direct_expense_detail)


# ── Customer Payments ────────────────────────────────────────────────


def _customer_payment_list(items):
    _transaction_list(items, "Customer Payments", "Customer", "customer_name", show_memo=True, resource="customer-payment")


def _customer_payment_detail(r):
    _transaction_detail(r, "Customer Payment", "Customer", "customer_name", resource="customer-payment")


_register("customer-payment", _customer_payment_list, _customer_payment_detail)


# ── Customer Credits ─────────────────────────────────────────────────


def _customer_credit_list(items):
    _transaction_list(items, "Customer Credits", "Customer", "customer_name", show_remaining=True, resource="customer-credit")


def _customer_credit_detail(r):
    _transaction_detail(r, "Customer Credit", "Customer", "customer_name", resource="customer-credit")


_register("customer-credit", _customer_credit_list, _customer_credit_detail)


# ── Customer Prepayments ─────────────────────────────────────────────


def _customer_prepayment_list(items):
    _transaction_list(items, "Customer Prepayments", "Customer", "customer_name", show_remaining=True, resource="customer-prepayment")


def _customer_prepayment_detail(r):
    _transaction_detail(r, "Customer Prepayment", "Customer", "customer_name", resource="customer-prepayment")


_register("customer-prepayment", _customer_prepayment_list, _customer_prepayment_detail)


# ── Customer Prepayment Applications ─────────────────────────────────


def _customer_prepayment_app_list(items):
    _transaction_list(items, "Customer Prepayment Applications", "Customer", "customer_name", resource="customer-prepayment-application")


def _customer_prepayment_app_detail(r):
    _transaction_detail(r, "Customer Prepayment Application", "Customer", "customer_name", resource="customer-prepayment-application")


_register("customer-prepayment-application", _customer_prepayment_app_list, _customer_prepayment_app_detail)


# ── Customer Deposits ────────────────────────────────────────────────


def _customer_deposit_list(items):
    _transaction_list(items, "Customer Deposits", "Customer", "customer_name", show_memo=True, resource="customer-deposit")


def _customer_deposit_detail(r):
    _transaction_detail(r, "Customer Deposit", "Customer", "customer_name", resource="customer-deposit")


_register("customer-deposit", _customer_deposit_list, _customer_deposit_detail)


# ── Customer Refunds ─────────────────────────────────────────────────


def _customer_refund_list(items):
    _transaction_list(items, "Customer Refunds", "Customer", "customer_name", resource="customer-refund")


def _customer_refund_detail(r):
    _transaction_detail(r, "Customer Refund", "Customer", "customer_name", resource="customer-refund")


_register("customer-refund", _customer_refund_list, _customer_refund_detail)


# ── Vendor Payments ──────────────────────────────────────────────────


def _vendor_payment_list(items):
    _transaction_list(items, "Vendor Payments", "Vendor", "vendor_name", show_memo=True, resource="vendor-payment")


def _vendor_payment_detail(r):
    _transaction_detail(r, "Vendor Payment", "Vendor", "vendor_name", resource="vendor-payment")


_register("vendor-payment", _vendor_payment_list, _vendor_payment_detail)


# ── Vendor Credits ───────────────────────────────────────────────────


def _vendor_credit_list(items):
    _transaction_list(items, "Vendor Credits", "Vendor", "vendor_name", show_remaining=True, resource="vendor-credit")


def _vendor_credit_detail(r):
    _transaction_detail(r, "Vendor Credit", "Vendor", "vendor_name", resource="vendor-credit")


_register("vendor-credit", _vendor_credit_list, _vendor_credit_detail)


# ── Vendor Prepayments ───────────────────────────────────────────────


def _vendor_prepayment_list(items):
    _transaction_list(items, "Vendor Prepayments", "Vendor", "vendor_name", show_remaining=True, resource="vendor-prepayment")


def _vendor_prepayment_detail(r):
    _transaction_detail(r, "Vendor Prepayment", "Vendor", "vendor_name", resource="vendor-prepayment")


_register("vendor-prepayment", _vendor_prepayment_list, _vendor_prepayment_detail)


# ── Vendor Prepayment Applications ───────────────────────────────────


def _vendor_prepayment_app_list(items):
    _transaction_list(items, "Vendor Prepayment Applications", "Vendor", "vendor_name", resource="vendor-prepayment-application")


def _vendor_prepayment_app_detail(r):
    _transaction_detail(r, "Vendor Prepayment Application", "Vendor", "vendor_name", resource="vendor-prepayment-application")


_register("vendor-prepayment-application", _vendor_prepayment_app_list, _vendor_prepayment_app_detail)


# ── Vendor Refunds ───────────────────────────────────────────────────


def _vendor_refund_list(items):
    _transaction_list(items, "Vendor Refunds", "Vendor", "vendor_name", resource="vendor-refund")


def _vendor_refund_detail(r):
    _transaction_detail(r, "Vendor Refund", "Vendor", "vendor_name", resource="vendor-refund")


_register("vendor-refund", _vendor_refund_list, _vendor_refund_detail)


# ── Journal Entry ────────────────────────────────────────────────────


def _journal_entry_list(items):
    _transaction_list(items, "Journal Entries", "Memo", "memo", resource="journal-entry")


def _journal_entry_detail(r):
    currency = r.get("currency_iso_4217_code") or r.get("company_currency", "")

    header = Text()
    header.append("JOURNAL ENTRY", style="bold")
    header.append(f"  {_display_id(r, 'journal-entry')}", style="bold cyan")
    status = r.get("record_status", "")
    if status:
        header.append(f"  {status.upper()}", style=_status_color(status))
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("Date:", r.get("date", "-"))
    details.add_row("Company:", r.get("company_name", "-"))
    details.add_row("Currency:", currency or "-")
    if r.get("memo"):
        details.add_row("Memo:", r["memo"])
    console.print(details)
    console.print()

    items = r.get("items", [])
    if items:
        je_table = Table(show_lines=True, title="Entries")
        je_table.add_column("#", justify="right", style="dim", width=4)
        je_table.add_column("Account", min_width=25)
        je_table.add_column("Description", min_width=20)
        je_table.add_column("Debit", justify="right", width=14)
        je_table.add_column("Credit", justify="right", width=14)

        for i, item in enumerate(items, 1):
            account = item.get("account_name") or item.get("account_number") or item.get("account_id") or ""
            je_table.add_row(
                str(i),
                str(account),
                item.get("memo", ""),
                _money(item.get("debit"), currency) if item.get("debit") else "",
                _money(item.get("credit"), currency) if item.get("credit") else "",
            )

        console.print(je_table)


_register("journal-entry", _journal_entry_list, _journal_entry_detail)


# ── Intercompany Journal Entry ──────────────────────────────────────


def _ije_list(items):
    table = Table(title="Intercompany Journal Entries", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("#", style="bold", justify="right")
    table.add_column("Date", justify="center")
    table.add_column("Companies", min_width=20)
    table.add_column("Memo", max_width=20)
    table.add_column("Currency", justify="center")
    table.add_column("Amount", justify="right", style="bold")
    table.add_column("Status")

    for r in items:
        currency = r.get("currency_iso_4217_code", "")
        companies = r.get("companies", [])
        company_names = ", ".join(c.get("name", "") for c in companies) if companies else r.get("company_name", "-")
        memo = r.get("memo", "") or ""
        amount = sum(float(item.get("debit") or 0) for item in r.get("items", []))
        table.add_row(
            _display_id(r, "intercompany-journal-entry"),
            str(r.get("record_number", "")),
            r.get("date", "-"),
            company_names,
            memo[:20] + ("..." if len(memo) > 20 else ""),
            currency,
            _money(amount or r.get("amount"), currency),
            _status_badge(r.get("record_status", "")),
        )

    console.print(table)


def _ije_detail(r):
    currency = r.get("currency_iso_4217_code", "")

    header = Text()
    header.append("INTERCOMPANY JOURNAL ENTRY", style="bold")
    header.append(f"  {_display_id(r, 'intercompany-journal-entry')}", style="bold cyan")
    status = r.get("record_status", "")
    if status:
        header.append(f"  {status.upper()}", style=_status_color(status))
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=20)
    details.add_column()
    details.add_row("Number:", str(r.get("record_number", "-")))
    details.add_row("Date:", r.get("date", "-"))
    tx_date = r.get("transaction_date")
    if tx_date and tx_date != r.get("date"):
        details.add_row("Transaction Date:", tx_date)
    companies = r.get("companies", [])
    if companies:
        details.add_row("Companies:", ", ".join(c.get("name", "") for c in companies))
    details.add_row("Currency:", currency or "-")
    exchange_rate = r.get("exchange_rate", "")
    if exchange_rate and exchange_rate not in ("1", "1.00", "1.00000000"):
        details.add_row("Exchange Rate:", exchange_rate)
    if r.get("memo"):
        details.add_row("Memo:", r["memo"])
    console.print(details)
    console.print()

    items = r.get("items", [])
    if items:
        items_sorted = sorted(items, key=lambda x: x.get("position", 0))
        je_table = Table(show_lines=True, title="Entries")
        je_table.add_column("#", justify="right", style="dim", width=4)
        je_table.add_column("Company", min_width=14)
        je_table.add_column("Account", min_width=20)
        je_table.add_column("Memo", min_width=16)
        je_table.add_column("Debit", justify="right", width=14)
        je_table.add_column("Credit", justify="right", width=14)
        je_table.add_column("Elim", justify="center", width=5)

        for i, item in enumerate(items_sorted, 1):
            account = item.get("account_name") or str(item.get("account_number", ""))
            elim = "\u2713" if item.get("eliminate") else ""
            je_table.add_row(
                str(i),
                item.get("company_name", "-"),
                account,
                item.get("memo", ""),
                _money(item.get("debit"), currency) if item.get("debit") else "",
                _money(item.get("credit"), currency) if item.get("credit") else "",
                elim,
            )

        console.print(je_table)


_register("intercompany-journal-entry", _ije_list, _ije_detail)


# ── Bank Transfer ────────────────────────────────────────────────────


def _bank_transfer_list(items):
    table = Table(title="Bank Transfers", show_lines=False)
    table.add_column("#", style="bold", justify="right")
    table.add_column("Date", justify="center")
    table.add_column("Company")
    table.add_column("From Account", min_width=14)
    table.add_column("Sent", justify="right")
    table.add_column("To Account", min_width=14)
    table.add_column("Received", justify="right")
    table.add_column("Status")

    for r in items:
        send_currency = r.get("credit_bank_account_currency", "")
        recv_currency = r.get("debit_bank_account_currency", "")
        table.add_row(
            _display_id(r, "bank-transfer"),
            r.get("date", "-"),
            r.get("company_name", "-"),
            r.get("credit_bank_account_name", "-"),
            _money(r.get("amount"), send_currency),
            r.get("debit_bank_account_name", "-"),
            _money(r.get("receiving_amount"), recv_currency),
            _status_badge(r.get("record_status", "")),
        )

    console.print(table)


def _bank_transfer_detail(r):
    header = Text()
    header.append("BANK TRANSFER", style="bold")
    header.append(f"  {_display_id(r, 'bank-transfer')}", style="bold cyan")
    status = r.get("record_status", "")
    if status:
        header.append(f"  {status.upper()}", style=_status_color(status))
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=20)
    details.add_column()
    details.add_row("Date:", r.get("date", "-"))
    details.add_row("Company:", r.get("company_name", "-"))
    details.add_row("From:", r.get("credit_bank_account_name", "-"))
    details.add_row("Sending Amount:", _money(r.get("amount"), r.get("credit_bank_account_currency", "")))
    details.add_row("To:", r.get("debit_bank_account_name", "-"))
    details.add_row("Receiving Amount:", _money(r.get("receiving_amount"), r.get("debit_bank_account_currency", "")))
    if r.get("exchange_rate") and r["exchange_rate"] != "1":
        details.add_row("Exchange Rate:", r["exchange_rate"])
    if r.get("memo"):
        details.add_row("Memo:", r["memo"])
    console.print(details)


_register("bank-transfer", _bank_transfer_list, _bank_transfer_detail)


# ── Fixed Asset ──────────────────────────────────────────────────────


def _fixed_asset_list(items):
    table = Table(title="Fixed Assets", show_lines=False)
    table.add_column("#", style="bold", justify="right")
    table.add_column("Name", min_width=20)
    table.add_column("Company")
    table.add_column("Purchase Date", justify="center")
    table.add_column("Cost", justify="right", style="bold")
    table.add_column("Status")

    for r in items:
        table.add_row(
            _display_id(r, "fixed-asset"),
            r.get("name", "-"),
            r.get("company_name", "-"),
            r.get("purchase_date", "-"),
            _money(r.get("cost"), r.get("currency_iso_4217_code", "")),
            _status_badge(r.get("record_status", r.get("status", ""))),
        )

    console.print(table)


def _fixed_asset_detail(r):
    header = Text()
    header.append("FIXED ASSET", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    status = r.get("record_status", r.get("status", ""))
    if status:
        header.append(f"  {status.upper()}", style=_status_color(status))
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=20)
    details.add_column()
    details.add_row("Number:", str(r.get("number", "-")))
    details.add_row("Company:", r.get("company_name", "-"))
    details.add_row("Purchase Date:", r.get("purchase_date", "-"))
    details.add_row("Cost:", _money(r.get("cost"), r.get("currency_iso_4217_code", "")))
    if r.get("serial_number"):
        details.add_row("Serial Number:", r["serial_number"])
    if r.get("memo"):
        details.add_row("Description:", r["memo"])
    console.print(details)


_register("fixed-asset", _fixed_asset_list, _fixed_asset_detail)


# ── Quote ────────────────────────────────────────────────────────────

_APPROVAL_COLORS = {"draft": "yellow", "awaiting_approval": "cyan", "approved": "green", "rejected": "red"}
_CADENCE_LABELS = {
    "one_time": "One-time",
    "daily": "Daily",
    "weekly": "Weekly",
    "monthly": "Monthly",
    "quarterly": "Quarterly",
    "semi_annually": "Semi-annually",
    "annually": "Annually",
}


def _approval_badge(status: str | None) -> str:
    if not status:
        return "-"
    color = _APPROVAL_COLORS.get(status, "white")
    return f"[{color}]{status.replace('_', ' ')}[/{color}]"


def _cadence(frequency: str | None, interval: int | None) -> str:
    label = _CADENCE_LABELS.get(frequency or "", frequency or "-")
    return f"{label} x{interval}" if interval and interval > 1 else label


def _quote_list(items):
    table = Table(title="Quotes", padding=(0, 0 if console.width < 100 else 1))
    table.add_column("ID", style="dim", no_wrap=True)
    table.add_column("#", style="bold", justify="right", no_wrap=True)
    table.add_column("Customer")
    table.add_column("Contract Start", justify="center")
    table.add_column("Valid Until", justify="center")
    table.add_column("Amount", justify="right", style="bold", no_wrap=True)
    table.add_column("Approval")

    for r in items:
        table.add_row(
            _fmt_id(r.get("id"), "quote"),
            str(r.get("number", "-")),
            Text(r.get("customer_name") or r.get("name") or "-"),
            r.get("contract_start_date", "-"),
            r.get("valid_until", "-"),
            _money(r.get("amount"), r.get("currency_iso_4217_code", "")),
            _approval_badge(r.get("send_status")),
        )

    console.print(table)


def _quote_detail(r):
    currency = r.get("currency_iso_4217_code", "")
    header = Text()
    header.append("QUOTE", style="bold")
    header.append(f"  #{r.get('number', '')}  {_fmt_id(r.get('id'), 'quote')}", style="bold cyan")
    status = r.get("send_status") or ""
    header.append(f"  {status.replace('_', ' ').upper()}", style=_APPROVAL_COLORS.get(status, "white"))
    if r.get("sent_at"):
        header.append("  SENT", style="green")
    console.print(Panel(header, expand=False))

    end = r.get("contract_end_date") or "ongoing"
    if r.get("contract_end_type") == "after":
        end = f"{end} ({r['number_of_months']} months)"
    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("Customer:", Text(r.get("customer_name") or r.get("name") or "-"))
    details.add_row("Company:", Text(r.get("company_name") or "-"))
    details.add_row("Contract:", f"{r.get('contract_start_date', '-')} to {end}")
    details.add_row("Valid Until:", r.get("valid_until", "-"))
    if r.get("memo"):
        details.add_row("Memo:", Text(r["memo"]))
    console.print(details)

    lines = Table(title="Lines", show_lines=False)
    lines.add_column("Item", min_width=10)
    lines.add_column("Billing")
    lines.add_column("Service Period", justify="center")
    lines.add_column("Quantity", justify="right")
    lines.add_column("Rate", justify="right")
    lines.add_column("Line TCV", justify="right", style="bold")
    for line in r.get("items") or []:
        start, end_date = line.get("service_start_date", "-"), line.get("service_end_date")
        period = start if start == end_date else f"{start} to {end_date or 'ongoing'}"
        item = (line.get("item_name") or "-") + (" (ramp)" if line.get("ramp_group_id") else "")
        lines.add_row(
            Text(item),
            _cadence(line.get("billing_frequency"), line.get("billing_interval")),
            period,
            _fmt_decimal(line.get("quantity")),
            _money(line.get("rate"), currency),
            _money(line.get("line_tcv"), currency) if line.get("line_tcv") is not None else "ongoing",
        )
    console.print(lines)

    totals = r.get("totals") or {}
    summary = Table.grid(padding=(0, 2))
    summary.add_column(style="dim", min_width=16)
    summary.add_column(justify="right")
    summary.add_row("One-time:", _money((totals.get("one_time") or {}).get("total"), currency))
    for bucket in totals.get("recurring") or []:
        summary.add_row(f"{_cadence(bucket.get('billing_frequency'), bucket.get('billing_interval'))}:", _money(bucket.get("total"), currency))
    summary.add_row("MRR / ARR:", f"{_money(totals.get('mrr'), currency)} / {_money(totals.get('arr'), currency)}")
    summary.add_row("First Invoice:", _money(totals.get("first_invoice_amount"), currency))
    summary.add_row("TCV:", _money(totals.get("tcv"), currency) if totals.get("tcv") is not None else "Ongoing")
    for year in totals.get("years") or []:
        summary.add_row(f"Year {year.get('year')}:", _money(year.get("total"), currency))
    console.print(summary)

    signers = sorted((p for p in r.get("recipients") or [] if p.get("signing_order")), key=lambda p: p["signing_order"])
    if signers:
        ordered = r.get("enforce_signing_order", True)
        label = "Signing order: " if ordered else "Signers (any order): "
        names = []
        for signer in signers:
            prefix = f"{signer['signing_order']}. " if ordered else ""
            names.append(f"{prefix}{signer.get('name') or signer.get('email')} ({signer.get('side')})")
        console.print(Text.assemble((label, "dim"), ", ".join(names)))


_register("quote", _quote_list, _quote_detail)


def _quote_text(value: str) -> Text:
    return Text("".join(char if char.isprintable() else " " for char in value))


def print_quote_signing(record: dict) -> None:
    status = record["signing_status"]
    heading = "No current signing request." if status == "none" else status.replace("_", " ").capitalize()
    if record["signers"]:
        heading += f"  {record['signed_count']} of {record['signer_count']} signed"
    console.print(Text(heading, style="bold"))
    console.print("Signed PDF available" if record["signed_pdf_ready"] else "Signed PDF unavailable")
    if status == "out_for_signature" and record.get("cutoff_at"):
        console.print(f"Signing ends at {_local_minute(record['cutoff_at'])}")

    if record["signers"]:
        table = Table("#", "Signer", "Side", "State", "Since", title="Signers")
        for signer in record["signers"]:
            name = _quote_text(signer["name"]) + "\n" + _quote_text(signer["email"])
            table.add_row(str(signer["signing_order"]), name, signer["side"], signer["state"], _local_minute(signer["state_at"]))
        console.print(table)

    if decline := record.get("decline"):
        console.print(_quote_text(f"{decline['signer_name']} <{decline['signer_email']}> declined at {_local_minute(decline['declined_at'])}"))
        if decline.get("reason"):
            console.print(_quote_text(decline["reason"]))

    if not record["signatures"]:
        console.print("No signatures recorded.")
        return
    history = Table("Round", "Signer", "Kind", "Signed", "Status", title="Signature history")
    for signature in record["signatures"]:
        state = Text("Signed", style="green")
        if signature["is_void"]:
            state = Text("Void", style="yellow")
            if cause := signature.get("void_cause"):
                state.append(f" ({cause})")
            if voided := signature.get("voided_at"):
                state.append(f"\n{_local_minute(voided)}")
        name = _quote_text(signature["signer_name"]) + "\n" + _quote_text(signature["signer_email"])
        history.add_row(str(signature["signing_round_id"]), name, signature["kind"], _local_minute(signature["signed_at"]), state)
    console.print(history)


def print_quote_sent_pdfs(rows: list[dict]) -> None:
    if not rows:
        console.print("No sent PDFs for this quote.")
        return
    table = Table(title="Sent PDFs")
    table.add_column("ID", style="bold", justify="right", no_wrap=True)
    table.add_column("Sent", no_wrap=True)
    table.add_column("File")
    table.add_column("Size", justify="right")
    for row in rows:
        table.add_row(str(row["id"]), _local_minute(row["sent_at"]), _quote_text(row["file_name"]), _file_size(row["size"]))
    console.print(table)


# ── Customer ─────────────────────────────────────────────────────────


def _customer_list(items):
    table = Table(title="Customers", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name", min_width=24, style="bold")
    table.add_column("Type")
    table.add_column("Email")
    table.add_column("Phone")
    table.add_column("Status")

    for r in items:
        table.add_row(
            str(r.get("id", "")),
            r.get("name", "-"),
            r.get("customer_type", "-"),
            r.get("email", "-"),
            r.get("phone", "-"),
            _status_badge(r.get("record_status", "")),
        )

    console.print(table)


def _customer_detail(r):
    header = Text()
    header.append("CUSTOMER", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Type:", r.get("customer_type", "-"))
    if r.get("email"):
        details.add_row("Email:", r["email"])
    if r.get("phone"):
        details.add_row("Phone:", r["phone"])
    if r.get("website"):
        details.add_row("Website:", r["website"])
    if r.get("parent_name"):
        details.add_row("Parent:", r["parent_name"])
    console.print(details)


_register("customer", _customer_list, _customer_detail)


# ── Vendor ───────────────────────────────────────────────────────────


def _vendor_list(items):
    table = Table(title="Vendors", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name", min_width=24, style="bold")
    table.add_column("Type")
    table.add_column("Email")
    table.add_column("Phone")
    table.add_column("Status")

    for r in items:
        table.add_row(
            str(r.get("id", "")),
            r.get("name", "-"),
            r.get("vendor_type", "-"),
            r.get("email", "-"),
            r.get("phone", "-"),
            _status_badge(r.get("record_status", "")),
        )

    console.print(table)


def _vendor_detail(r):
    header = Text()
    header.append("VENDOR", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Type:", r.get("vendor_type", "-"))
    if r.get("email"):
        details.add_row("Email:", r["email"])
    if r.get("phone"):
        details.add_row("Phone:", r["phone"])
    if r.get("website"):
        details.add_row("Website:", r["website"])
    console.print(details)


_register("vendor", _vendor_list, _vendor_detail)


# ── Item ─────────────────────────────────────────────────────────────


def _item_list(items):
    table = Table(title="Items", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name", min_width=24, style="bold")
    table.add_column("SKU")
    table.add_column("Type")
    table.add_column("Expense Account")
    table.add_column("Income Account")

    for r in items:
        table.add_row(
            str(r.get("id", "")),
            r.get("name", "-"),
            r.get("sku", "-"),
            r.get("item_type", "-"),
            str(r.get("expense_account_id", "-")),
            str(r.get("income_account_id", "-")),
        )

    console.print(table)


def _item_detail(r):
    header = Text()
    header.append("ITEM", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=18)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("SKU:", r.get("sku", "-"))
    details.add_row("Type:", r.get("item_type", "-"))
    if r.get("expense_account_id"):
        details.add_row("Expense Account:", str(r["expense_account_id"]))
    if r.get("income_account_id"):
        details.add_row("Income Account:", str(r["income_account_id"]))
    if r.get("description"):
        details.add_row("Description:", r["description"])
    console.print(details)


_register("item", _item_list, _item_detail)


# ── Account ──────────────────────────────────────────────────────────


def _account_list(items):
    table = Table(title="Chart of Accounts", show_lines=False)
    table.add_column("Number", justify="right", style="bold")
    table.add_column("Name", min_width=28)
    table.add_column("Type")
    table.add_column("Description", max_width=30)
    table.add_column("Active")

    for r in items:
        active = "[green]active[/green]" if r.get("is_active", True) else "[dim]inactive[/dim]"
        desc = r.get("description", "") or ""
        table.add_row(
            str(r.get("number", "")),
            r.get("name", "-"),
            r.get("account_type", "-"),
            desc[:30] + ("..." if len(desc) > 30 else ""),
            active,
        )

    console.print(table)


def _account_detail(r):
    header = Text()
    header.append("ACCOUNT", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("Number:", str(r.get("number", "-")))
    details.add_row("Type:", r.get("account_type", "-"))
    details.add_row("Currency:", r.get("currency_iso_4217_code", "-"))
    if r.get("description"):
        details.add_row("Description:", r["description"])
    active = "Active" if r.get("is_active", True) else "Inactive"
    details.add_row("Status:", active)
    console.print(details)


_register("account", _account_list, _account_detail)


# ── Company ──────────────────────────────────────────────────────────


def _company_list(items):
    table = Table(title="Companies", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name", min_width=24, style="bold")
    table.add_column("Currency")
    table.add_column("Country")

    for r in items:
        table.add_row(
            str(r.get("id", "")),
            r.get("name", "-"),
            r.get("currency_iso_4217_code", "-"),
            r.get("country", "-"),
        )

    console.print(table)


def _company_detail(r):
    header = Text()
    header.append("COMPANY", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Currency:", r.get("currency_iso_4217_code", "-"))
    if r.get("country"):
        details.add_row("Country:", r["country"])
    console.print(details)


_register("company", _company_list, _company_detail)


# ── Contract ─────────────────────────────────────────────────────────


def _contract_list(items):
    table = Table(title="Contracts", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("#", style="bold", justify="right")
    table.add_column("Name", min_width=20)
    table.add_column("Customer")
    table.add_column("Start", justify="center")
    table.add_column("End", justify="center")
    table.add_column("Currency")
    table.add_column("Status")

    for r in items:
        table.add_row(
            str(r.get("id", "")),
            str(r.get("number", r.get("id", ""))),
            r.get("name", "-"),
            r.get("customer_name", "-"),
            r.get("start_date", "-"),
            r.get("end_date", "-"),
            r.get("currency_iso_4217_code", "-"),
            _status_badge(r.get("status", "")),
        )

    console.print(table)


def _contract_detail(r):
    header = Text()
    header.append("CONTRACT", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    status = r.get("status", "")
    if status:
        header.append(f"  {status.upper()}", style=_status_color(status))
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Customer:", r.get("customer_name", "-"))
    details.add_row("Company:", r.get("company_name", "-"))
    details.add_row("Start Date:", r.get("start_date", "-"))
    details.add_row("End Date:", r.get("end_date", "-"))
    details.add_row("Currency:", r.get("currency_iso_4217_code", "-"))
    console.print(details)


_register("contract", _contract_list, _contract_detail)


# ── Budget ───────────────────────────────────────────────────────────


def _budget_list(items):
    table = Table(title="Budgets", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name", min_width=24, style="bold")
    table.add_column("Company")
    table.add_column("Start", justify="center")
    table.add_column("End", justify="center")

    for r in items:
        table.add_row(
            str(r.get("id", "")),
            r.get("name", "-"),
            r.get("company_name", "-"),
            r.get("start_date", "-"),
            r.get("end_date", "-"),
        )

    console.print(table)


def _budget_detail(r):
    header = Text()
    header.append("BUDGET", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Company:", r.get("company_name", "-"))
    details.add_row("Start:", r.get("start_date", "-"))
    details.add_row("End:", r.get("end_date", "-"))
    console.print(details)


_register("budget", _budget_list, _budget_detail)


# ── Classification ───────────────────────────────────────────────────


def _classification_list(items):
    table = Table(title="Classifications", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name", min_width=24, style="bold")

    for r in items:
        table.add_row(str(r.get("id", "")), r.get("name", "-"))

    console.print(table)


def _classification_detail(r):
    header = Text()
    header.append("CLASSIFICATION", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Name:", r.get("name", "-"))
    console.print(details)


_register("classification", _classification_list, _classification_detail)


class ClassificationLine(TypedDict):
    """One row of `GET /classifications-lines/` (the public v2 line schema)."""

    id: int
    name: str
    is_active: bool
    classification_id: int
    classification_name: str


def _classification_line_list(items: list[ClassificationLine]) -> None:
    """Render lines with their parent classification, since the list spans all of them."""
    table = Table(title="Classification Lines", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name", min_width=24, style="bold")
    table.add_column("Classification", min_width=16)
    table.add_column("Active")

    for r in items:
        table.add_row(
            str(r["id"]),
            r["name"],
            r["classification_name"],
            "yes" if r["is_active"] else "no",
        )

    console.print(table)


_register("classification-line", _classification_line_list, None)


# ── Webhook ──────────────────────────────────────────────────────────


class Webhook(TypedDict):
    """One webhook as `/webhooks/` returns it. `secret` is only present on create."""

    uuid: str
    url: str
    topics: list[str]
    is_active: bool
    disabled_at: str | None
    disabled_reason: str
    created_at: str
    last_modified_at: str
    secret: NotRequired[str]


class WebhookTopic(TypedDict):
    """One entry from `/webhooks/topics/`."""

    name: str


class WebhookDelivery(TypedDict):
    """One delivery attempt from `/webhooks/{uuid}/deliveries/`."""

    event_id: str
    topic: str
    status: str
    attempts: int
    response_status: int | None
    last_error: str
    created_at: str
    delivered_at: str | None


def _webhook_state(r: Webhook, *, verbose: bool = False) -> str:
    """
    Active, inactive, or auto-disabled.

    The verbose form adds when and why it was auto-disabled, which explains missing
    events; the list keeps one word so the UUID and URL keep their width.
    """
    if r["disabled_at"]:
        if not verbose:
            return "[red]disabled[/red]"
        reason = f": {r['disabled_reason']}" if r["disabled_reason"] else ""
        return f"[red]disabled {r['disabled_at'][:10]}{reason}[/red]"
    return "[green]active[/green]" if r["is_active"] else "[yellow]inactive[/yellow]"


def _webhook_list(items: list[Webhook]) -> None:
    table = Table(title="Webhooks", show_lines=False)
    table.add_column("UUID", style="dim", no_wrap=True)
    table.add_column("URL", style="bold", overflow="fold")
    table.add_column("Topics", justify="right")
    table.add_column("State", no_wrap=True)

    for r in items:
        table.add_row(r["uuid"], r["url"], str(len(r["topics"])), _webhook_state(r))

    console.print(table)


def _webhook_detail(r: Webhook) -> None:
    header = Text()
    header.append("WEBHOOK", style="bold")
    header.append(f"  {r['url']}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("UUID:", r["uuid"])
    details.add_row("State:", _webhook_state(r, verbose=True))
    details.add_row("Topics:", "\n".join(r["topics"]) or "[yellow]none: receives no events[/yellow]")
    details.add_row("Created:", _local_minute(r["created_at"]))
    details.add_row("Modified:", _local_minute(r["last_modified_at"]))
    console.print(details)

    # Create is the only response that carries the secret, and the API never returns it again.
    if secret := r.get("secret"):
        console.print(
            Panel(
                f"[bold]{secret}[/bold]\n\nSave this signing secret now. DualEntry will not show it again.",
                title="Signing secret",
                border_style="yellow",
                expand=False,
            )
        )


def _local_minute(iso: str) -> str:
    """
    Show an API timestamp in the viewer's timezone, to the minute.

    The API returns UTC (`...+00:00`); cutting the string would drop the offset and
    leave a UTC time that reads as local. A naive timestamp is shown as given.
    """
    moment = datetime.fromisoformat(iso)
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return moment.strftime("%Y-%m-%d %H:%M")


def _webhook_delivery_list(items: list[WebhookDelivery]) -> None:
    table = Table(title="Webhook Deliveries", show_lines=False)
    table.add_column("Created", style="dim", no_wrap=True)
    table.add_column("Topic", style="bold", overflow="fold")
    table.add_column("Status")
    table.add_column("Tries", justify="right")
    table.add_column("HTTP", justify="right")
    table.add_column("Error", max_width=40)

    for r in items:
        http = str(r["response_status"]) if r["response_status"] is not None else "-"
        table.add_row(_local_minute(r["created_at"]), r["topic"], r["status"], str(r["attempts"]), http, r["last_error"] or "-")

    console.print(table)


_register("webhook", _webhook_list, _webhook_detail)
_register("webhook-delivery", _webhook_delivery_list, None)


# ── Depreciation Book ────────────────────────────────────────────────


def _depreciation_book_list(items):
    table = Table(title="Depreciation Books", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name", min_width=24, style="bold")
    table.add_column("Method")

    for r in items:
        table.add_row(str(r.get("id", "")), r.get("name", "-"), r.get("method", "-"))

    console.print(table)


def _depreciation_book_detail(r):
    header = Text()
    header.append("DEPRECIATION BOOK", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Name:", r.get("name", "-"))
    details.add_row("Method:", r.get("method", "-"))
    console.print(details)


_register("depreciation-book", _depreciation_book_list, _depreciation_book_detail)


# ── Workflow ─────────────────────────────────────────────────────────


def _workflow_list(items):
    table = Table(title="Workflows", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name", min_width=24, style="bold")
    table.add_column("Status")

    for r in items:
        table.add_row(str(r.get("id", "")), r.get("name", "-"), _status_badge(r.get("status", "")))

    console.print(table)


def _workflow_detail(r):
    header = Text()
    header.append("WORKFLOW", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Name:", r.get("name", "-"))
    console.print(details)


_register("workflow", _workflow_list, _workflow_detail)


# ── Custom field ─────────────────────────────────────────────────────


def _custom_field_list(items):
    table = Table(title="Custom Fields", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name", min_width=20, style="bold")
    table.add_column("Type")
    table.add_column("Active")

    for r in items:
        table.add_row(
            str(r.get("id", "")),
            r.get("name", "-"),
            str(r.get("field_type", "-")),
            "yes" if r.get("is_active") else "no",
        )

    console.print(table)


def _custom_field_detail(r):
    header = Text()
    header.append("CUSTOM FIELD", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Name:", r.get("name", "-"))
    details.add_row("Type:", str(r.get("field_type", "-")))
    details.add_row("Active:", "yes" if r.get("is_active") else "no")
    console.print(details)


_register("custom-field", _custom_field_list, _custom_field_detail)


# ── Product tax code ─────────────────────────────────────────────────


def _product_tax_code_list(items):
    table = Table(title="Product Tax Codes", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Code", style="bold")
    table.add_column("Description", min_width=24)
    table.add_column("Active")

    for r in items:
        table.add_row(
            str(r.get("id", "")),
            r.get("code", "-"),
            (r.get("description") or "-")[:40],
            "yes" if r.get("is_active") else "no",
        )

    console.print(table)


def _product_tax_code_detail(r):
    header = Text()
    header.append("PRODUCT TAX CODE", style="bold")
    header.append(f"  {r.get('code', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Code:", r.get("code", "-"))
    details.add_row("Description:", r.get("description", "-"))
    details.add_row("Source:", str(r.get("source", "-")))
    details.add_row("Active:", "yes" if r.get("is_active") else "no")
    console.print(details)


_register("product-tax-code", _product_tax_code_list, _product_tax_code_detail)


# ── VAT rate ─────────────────────────────────────────────────────────


def _vat_rate_list(items):
    table = Table(title="VAT Rates", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Country")
    table.add_column("Name", min_width=20, style="bold")
    table.add_column("Rate", justify="right")
    table.add_column("Active")

    for r in items:
        table.add_row(
            str(r.get("id", "")),
            r.get("country_code", "-"),
            r.get("name", "-"),
            str(r.get("rate", "-")),
            "yes" if r.get("is_active") else "no",
        )

    console.print(table)


def _vat_rate_detail(r):
    header = Text()
    header.append("VAT RATE", style="bold")
    header.append(f"  {r.get('name', '')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r.get("id", "-")))
    details.add_row("Country:", r.get("country_code", "-"))
    details.add_row("Name:", r.get("name", "-"))
    details.add_row("Rate:", str(r.get("rate", "-")))
    details.add_row("Type:", str(r.get("rate_type", "-")))
    details.add_row("Tax type:", str(r.get("tax_type", "-")))
    details.add_row("Valid from:", str(r.get("valid_from", "-")))
    details.add_row("Valid to:", str(r.get("valid_to", "-")))
    console.print(details)


_register("vat-rate", _vat_rate_list, _vat_rate_detail)


# ── GST tax rate ─────────────────────────────────────────────────────


class GstTaxRateComponent(TypedDict):
    """One part of a split rate, e.g. the CGST half of an India intra-state rate."""

    id: int
    component_type: str
    rate: str
    region: str | None
    position: int


class GstTaxRate(TypedDict):
    """One rate from `/gst-tax-rates/`. `rate` is a fraction: "0.100000" is 10%."""

    id: int
    country_code: str
    name: str
    rate: str
    tax_treatment: str
    supply_category: str | None
    region: str | None
    valid_from: str
    valid_to: str | None
    is_active: bool
    is_system: bool
    description: str | None
    components: list[GstTaxRateComponent]


def _fraction_as_percent(value: str | float) -> str:
    """
    Show an API rate fraction as a percentage: "0.100000" → "10%", "0.087500" → "8.75%".

    The raw fraction is easy to misread as a percentage (0.1%), so human output
    converts it. A value that isn't a number is shown as given.
    """
    try:
        percent = (Decimal(str(value)) * 100).normalize()
    except InvalidOperation:
        return str(value)
    if not percent.is_finite():
        return str(value)
    return f"{percent:f}%"


def _gst_place(r: GstTaxRate) -> str:
    """Country, plus the province or state when the rate is regional (e.g. "CA (ON)")."""
    return r["country_code"] + (f" ({r['region']})" if r["region"] else "")


def _gst_tax_rate_list(items: list[GstTaxRate]) -> None:
    table = Table(title="GST Tax Rates", show_lines=False)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Country")
    table.add_column("Name", min_width=20, style="bold")
    table.add_column("Treatment")
    table.add_column("Rate", justify="right")
    table.add_column("Active")

    for r in items:
        table.add_row(
            str(r["id"]),
            _gst_place(r),
            r["name"],
            r["tax_treatment"],
            _fraction_as_percent(r["rate"]),
            "yes" if r["is_active"] else "no",
        )

    console.print(table)


def _gst_tax_rate_detail(r: GstTaxRate) -> None:
    header = Text()
    header.append("GST TAX RATE", style="bold")
    header.append(f"  {r['name']}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("ID:", str(r["id"]))
    details.add_row("Country:", _gst_place(r))
    details.add_row("Rate:", _fraction_as_percent(r["rate"]))
    details.add_row("Treatment:", r["tax_treatment"])
    if r["supply_category"]:
        details.add_row("Supply:", r["supply_category"])
    details.add_row("Valid:", f"{r['valid_from']} to {r['valid_to'] or 'open-ended'}")
    details.add_row("Active:", "yes" if r["is_active"] else "no")
    details.add_row("System rate:", "yes" if r["is_system"] else "no")
    if r["description"]:
        details.add_row("Description:", r["description"])
    console.print(details)

    # Split rates (CGST + SGST, GST + PST) apply as parts; show how the total breaks down.
    if r["components"]:
        parts = Table(title="Components", show_lines=False)
        parts.add_column("Type", style="bold")
        parts.add_column("Rate", justify="right")
        parts.add_column("Region")
        for c in sorted(r["components"], key=lambda c: c["position"]):
            parts.add_row(c["component_type"], _fraction_as_percent(c["rate"]), c["region"] or "-")
        console.print(parts)


_register("gst-tax-rate", _gst_tax_rate_list, _gst_tax_rate_detail)


# ── Statistical journal ──────────────────────────────────────────────


def _statistical_journal_list(items):
    table = Table(title="Statistical Journals", show_lines=False)
    table.add_column("#", style="dim", justify="right")
    table.add_column("Date")
    table.add_column("Period")
    table.add_column("Account")
    table.add_column("Status")
    table.add_column("Memo", min_width=20)

    for r in items:
        table.add_row(
            _fmt_id(r.get("number"), "statistical-journal"),
            str(r.get("date", "-")),
            str(r.get("period", "-")),
            str(r.get("account_number") or "-"),
            _status_badge(r.get("record_status", "")),
            (r.get("memo") or "-")[:40],
        )

    console.print(table)


def _statistical_journal_detail(r):
    header = Text()
    header.append("STATISTICAL JOURNAL", style="bold")
    header.append(f"  {_fmt_id(r.get('number'), 'statistical-journal')}", style="bold cyan")
    console.print(Panel(header, expand=False))

    details = Table.grid(padding=(0, 2))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("Number:", _fmt_id(r.get("number"), "statistical-journal"))
    details.add_row("Date:", str(r.get("date", "-")))
    details.add_row("Period:", str(r.get("period", "-")))
    details.add_row("Status:", _status_badge(r.get("record_status", "")))
    details.add_row("Account:", f"{r.get('account_number', '-')} {r.get('account_name', '')}".strip())
    details.add_row("Memo:", r.get("memo", "-"))
    console.print(details)


_register("statistical-journal", _statistical_journal_list, _statistical_journal_detail)


# ── Export jobs (destination data refresh) ───────────────────────────


def _export_job_status_style(status: str | None) -> str:
    return {
        "pending": "yellow",
        "running": "cyan",
        "completed": "green",
        "failed": "red",
    }.get(status or "", "white")


def _export_job_list(items: list[dict]) -> None:
    table = Table(title="Export Jobs", show_header=True, header_style="bold")
    table.add_column("ID", style="cyan")
    table.add_column("Status")
    table.add_column("Integration")
    table.add_column("Created")
    table.add_column("Started")
    table.add_column("Completed")
    for item in items:
        status = item.get("status") or "-"
        table.add_row(
            str(item.get("id", "-")),
            Text(str(status), style=_export_job_status_style(status if isinstance(status, str) else None)),
            str(item.get("integration_id") or "-"),
            str(item.get("created_at") or "-")[:19],
            str(item.get("started_at") or "-")[:19],
            str(item.get("completed_at") or "-")[:19],
        )
    console.print(table)


def _export_job_detail(r: dict) -> None:
    status = r.get("status") or "-"
    header = Text()
    header.append("Export Job ", style="bold")
    header.append(str(r.get("id", "-")), style="bold cyan")
    header.append("  ")
    header.append(str(status), style=_export_job_status_style(status if isinstance(status, str) else None))
    console.print(Panel(header, expand=False))

    details = Table(show_header=False, box=None, padding=(0, 1))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("Integration:", str(r.get("integration_id") or "-"))
    details.add_row("Created:", str(r.get("created_at") or "-"))
    details.add_row("Started:", str(r.get("started_at") or "-"))
    details.add_row("Completed:", str(r.get("completed_at") or "-"))
    if r.get("error"):
        details.add_row("Error:", Text(str(r["error"]), style="red"))
    console.print(details)


_register("export-job", _export_job_list, _export_job_detail)


# ── Intercompany bill jobs ───────────────────────────────────────────

_BILL_JOB_KINDS = {"create_drafts": "Create drafts", "create_and_post": "Create and post", "post_bills": "Post bills"}
_BILL_JOB_COLORS = {
    "in_progress": "cyan",
    "completed": "green",
    "partially_failed": "yellow",
    "failed": "red",
    "created": "green",
    "posted": "green",
    "for_approval": "cyan",
    "skipped": "yellow",
}
_BILL_JOB_COUNTS = (("created_count", "Created"), ("posted_count", "Posted"), ("for_approval_count", "For approval"), ("skipped_count", "Skipped"), ("failed_count", "Failed"))


def _bill_job_status(status: str) -> Text:
    return Text(status.replace("_", " "), style=_BILL_JOB_COLORS.get(status, "white"))


def _bill_job_bill(bill: dict | None) -> str:
    if bill is None:
        return "-"
    if not bill["has_access"]:
        return "No access"
    return bill.get("code") or _fmt_id(bill["id"], "bill")


def _bill_job_list(items: list[dict]) -> None:
    table = Table(title="Intercompany Bill Jobs", show_lines=False)
    table.add_column("ID", style="cyan")
    table.add_column("Kind")
    table.add_column("Status")
    table.add_column("Total", justify="right")
    table.add_column("Result")
    table.add_column("Started by")
    table.add_column("Created")
    for r in items:
        table.add_row(
            str(r["id"]),
            _BILL_JOB_KINDS.get(r["kind"], r["kind"]),
            _bill_job_status(r["display_status"]),
            str(r["total_count"]),
            ", ".join(f"{r[key]} {label.lower()}" for key, label in _BILL_JOB_COUNTS if r[key]) or "-",
            Text(r.get("created_by_name") or "-"),
            r["created_at"][:16].replace("T", " "),
        )
    console.print(table)


def _bill_job_detail(r: dict) -> None:
    header = Text()
    header.append("Intercompany Bill Job ", style="bold")
    header.append(str(r["id"]), style="bold cyan")
    header.append("  ")
    header.append_text(_bill_job_status(r["display_status"]))
    console.print(Panel(header, expand=False))

    details = Table(show_header=False, box=None, padding=(0, 1))
    details.add_column(style="dim", min_width=16)
    details.add_column()
    details.add_row("Kind:", _BILL_JOB_KINDS.get(r["kind"], r["kind"]))
    details.add_row("Started by:", Text(r.get("created_by_name") or "-"))
    if r.get("agent"):
        details.add_row("Started from:", Text(r["agent"].get("client_name") or r["agent"]["channel"]))
    details.add_row("Created:", r["created_at"])
    details.add_row("Completed:", r.get("completed_at") or "-")
    details.add_row("Total:", str(r["total_count"]))
    for key, label in _BILL_JOB_COUNTS:
        if r[key]:
            details.add_row(f"{label}:", str(r[key]))
    if r.get("error"):
        details.add_row("Error:", Text(r["error"], style="red"))
    console.print(details)

    if not r["items"]:
        return
    table = Table(show_lines=False)
    table.add_column("Invoice", no_wrap=True)
    table.add_column("Bill", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Message")
    for item in r["items"]:
        table.add_row(
            Text(item.get("invoice_code") or _fmt_id(item.get("invoice_id"), "invoice")),
            Text(_bill_job_bill(item.get("bill"))),
            _bill_job_status(item["status"]),
            Text(item.get("message") or "-"),
        )
    console.print(table)


_register("intercompany-bill-job", _bill_job_list, _bill_job_detail)


# ── Recurring records (use generic transaction pattern) ──────────────

for _prefix in ("recurring-invoice", "recurring-bill", "recurring-journal-entry"):
    _register(_prefix, None, None)  # falls back to generic


# ── Generic fallback ─────────────────────────────────────────────────


def _print_generic_list(items: list[dict]) -> None:
    if not items:
        console.print("No results.")
        return
    table = Table()
    # Pick useful columns: skip nested objects and long fields
    columns = [k for k in items[0] if not isinstance(items[0][k], (dict, list))][:12]
    for col in columns:
        table.add_column(col)
    for item in items:
        table.add_row(*[str(item.get(col, ""))[:40] for col in columns])
    console.print(table)


def _print_generic_detail(item: dict) -> None:
    table = Table(show_header=False)
    table.add_column("Field", style="bold")
    table.add_column("Value")
    for key, value in item.items():
        if isinstance(value, (dict, list)):
            value = json.dumps(value, indent=2)
        table.add_row(key, str(value)[:100])
    console.print(table)


# ── Helpers ──────────────────────────────────────────────────────────


def _money(value, currency: str = "") -> str:
    if value is None:
        return "-"
    try:
        num = float(value)
    except (ValueError, TypeError):
        return str(value)
    symbol = _currency_symbol(currency)
    return f"{symbol}{num:,.2f}"


def _currency_symbol(code: str) -> str:
    symbols = {"USD": "$", "EUR": "\u20ac", "GBP": "\u00a3", "CAD": "CA$", "AUD": "A$"}
    return symbols.get(code, f"{code} " if code else "")


def _fmt_decimal(value) -> str:
    try:
        num = float(value)
    except (ValueError, TypeError):
        return str(value)
    if num == int(num):
        return str(int(num))
    return f"{num:.2f}"


def _calc_line_amount(qty, rate) -> str:
    try:
        return f"{float(qty) * float(rate):.2f}"
    except (ValueError, TypeError):
        return "0.00"


def _status_color(status: str) -> str:
    return {"draft": "yellow", "posted": "green", "archived": "dim", "active": "green", "inactive": "dim"}.get(status, "white")


def _status_badge(status: str) -> str:
    if not status:
        return "-"
    color = _status_color(status)
    return f"[{color}]{status}[/{color}]"


# ── Record lines (`<resource> lines <number>`) ───────────────────────

_APPLIED_TO = (
    ("invoice_number", "Invoice"),
    ("bill_number", "Bill"),
    ("customer_credit_number", "Customer credit"),
    ("vendor_credit_number", "Vendor credit"),
    ("vendor_prepayment_number", "Vendor prepayment"),
    ("cash_sale_number", "Cash sale"),
    ("vendor_refund_number", "Vendor refund"),
)


def _first(row: dict, *keys: str) -> object:
    return next((row[k] for k in keys if row.get(k) not in (None, "")), None)


def _line_account(row: dict) -> object:
    number, name = row.get("account_number"), row.get("account_name")
    if number and name:
        return f"{number} {name}"
    return _first(row, "account_number", "account_name", "account_id")


def _line_applied_to(row: dict) -> str | None:
    return next((f"{label} {row[key]}" for key, label in _APPLIED_TO if row.get(key) not in (None, "")), None)


def _nonzero(value: object) -> object:
    try:
        return None if value is None or float(value) == 0 else value
    except (ValueError, TypeError):
        return value


class _LineColumn(NamedTuple):
    header: str
    value: Callable[[dict], object]
    render: Callable[[object], str] = str
    justify: str = "left"


# Fixed order; a column shows only when a row on the page has a value in it.
_LINE_COLUMNS = (
    _LineColumn("#", lambda r: r.get("position"), lambda position: str(int(position) + 1), "right"),
    _LineColumn("Description", lambda r: _first(r, "memo", "description", "expense_description")),
    _LineColumn("Item", lambda r: _first(r, "item_name", "item_id")),
    _LineColumn("Location", lambda r: _first(r, "location_name", "location_id")),
    _LineColumn("Account", _line_account),
    _LineColumn("Applied to", _line_applied_to),
    _LineColumn("Name", lambda r: _first(r, "customer_name", "vendor_name")),
    _LineColumn("Quantity", lambda r: r.get("quantity"), _fmt_decimal, "right"),
    _LineColumn("Rate", lambda r: r.get("rate"), _money, "right"),
    _LineColumn("Debit", lambda r: _nonzero(r.get("debit")), _money, "right"),
    _LineColumn("Credit", lambda r: _nonzero(r.get("credit")), _money, "right"),
    _LineColumn("Value", lambda r: r.get("value"), _fmt_decimal, "right"),
    _LineColumn("Amount", lambda r: r.get("amount"), _money, "right"),
)


def _line_list(items: list[dict]) -> None:
    cells = [[column.value(row) for column in _LINE_COLUMNS] for row in items]
    shown = [i for i in range(len(_LINE_COLUMNS)) if any(row[i] not in (None, "") for row in cells)]
    table = Table()
    for i in shown:
        table.add_column(_LINE_COLUMNS[i].header, justify=_LINE_COLUMNS[i].justify)
    for row in cells:
        table.add_row(*["" if row[i] in (None, "") else _LINE_COLUMNS[i].render(row[i]) for i in shown])
    console.print(table)


_register("line", _line_list, None)
