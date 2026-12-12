"""Inbox queues (transactions and records awaiting approval) the CRUD factory does not cover."""

from __future__ import annotations

import typer

from dualentry_cli.cli import HelpfulGroup
from dualentry_cli.commands import AllPages, EndDate, FilterValues, Format, Limit, Offset, Search, StartDate, with_list_filters
from dualentry_cli.commands.actions import run_get, run_list
from dualentry_cli.commands.extra_filters import ROUTE_TO_EXTRA_FILTERS

ApprovalStatus = typer.Option(None, "--approval-status", help="Filter by approval status, e.g. pending")


def add_inbox_commands(app: typer.Typer) -> None:
    """Add `transactions` and `records` groups to the inbox app."""
    transactions_app = typer.Typer(help="Transactions waiting in the approval inbox", no_args_is_help=True, cls=HelpfulGroup)
    records_app = typer.Typer(help="Records (customers, vendors, items, ...) waiting in the approval inbox", no_args_is_help=True, cls=HelpfulGroup)
    app.add_typer(transactions_app, name="transactions")
    app.add_typer(records_app, name="records")

    @transactions_app.command("list")
    @with_list_filters(ROUTE_TO_EXTRA_FILTERS["inbox/transactions"])
    def transactions_list(
        limit: int = Limit,
        offset: int = Offset,
        all_pages: bool = AllPages,
        search: str | None = Search,
        transaction_type: str | None = typer.Option(None, "--transaction-type", help="Filter by transaction type, e.g. invoice"),
        approval_status: str | None = ApprovalStatus,
        company: str | None = typer.Option(None, "--company", "-c", help="Filter by company ID"),
        start_date: str | None = StartDate,
        end_date: str | None = EndDate,
        output: str = Format,
        filter_values: FilterValues | None = None,
    ) -> None:
        """List transactions in the approval inbox."""
        run_list(
            "inbox/transactions",
            resource="inbox-transaction",
            resume_flags={
                "search": "--search",
                "transaction_type": "--transaction-type",
                "approval_status": "--approval-status",
                "company_id": "--company",
                "start_date": "--start-date",
                "end_date": "--end-date",
            },
            limit=limit,
            offset=offset,
            all_pages=all_pages,
            output=output,
            search=search,
            transaction_type=transaction_type,
            approval_status=approval_status,
            company_id=company,
            start_date=start_date,
            end_date=end_date,
            extra=filter_values,
        )

    @transactions_app.command("get")
    def transactions_get(
        record_id: int = typer.Argument(help="Record ID, from the inbox list"),
        transaction_type: str = typer.Option(..., "--transaction-type", help="Transaction type, e.g. invoice"),
        output: str = Format,
    ) -> None:
        """Get one transaction from the approval inbox."""
        run_get(f"/inbox/transactions/{record_id}/", resource="inbox-transaction", output=output, params={"transaction_type": transaction_type})

    @records_app.command("list")
    @with_list_filters(ROUTE_TO_EXTRA_FILTERS["inbox/records"])
    def records_list(
        limit: int = Limit,
        offset: int = Offset,
        all_pages: bool = AllPages,
        search: str | None = Search,
        record_type: str | None = typer.Option(None, "--record-type", help="Filter by record type, e.g. vendor"),
        approval_status: str | None = ApprovalStatus,
        output: str = Format,
        filter_values: FilterValues | None = None,
    ) -> None:
        """List records in the approval inbox."""
        run_list(
            "inbox/records",
            resource="inbox-record",
            resume_flags={"search": "--search", "record_type": "--record-type", "approval_status": "--approval-status"},
            limit=limit,
            offset=offset,
            all_pages=all_pages,
            output=output,
            search=search,
            record_type=record_type,
            approval_status=approval_status,
            extra=filter_values,
        )

    @records_app.command("get")
    def records_get(
        record_id: int = typer.Argument(help="Record ID, from the inbox list"),
        record_type: str = typer.Option(..., "--record-type", help="Record type, e.g. vendor"),
        output: str = Format,
    ) -> None:
        """Get one record from the approval inbox."""
        run_get(f"/inbox/records/{record_id}/", resource="inbox-record", output=output, params={"record_type": record_type})
