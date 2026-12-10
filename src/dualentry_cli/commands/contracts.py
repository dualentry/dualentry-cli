"""Contract sub-resources the CRUD factory does not cover: usage and change orders."""

from __future__ import annotations

from pathlib import Path

import typer

from dualentry_cli.cli import HelpfulGroup
from dualentry_cli.commands import AllPages, FilterValues, Format, Limit, Offset, Search, Status, UpdatedAfter, UpdatedBefore, with_list_filters
from dualentry_cli.commands.actions import load_json_file, run_get, run_list, run_post, run_put
from dualentry_cli.commands.extra_filters import ROUTE_TO_EXTRA_FILTERS

ContractId = typer.Argument(help="Contract ID")
JsonFile = typer.Option(..., "--file", "-f", help="JSON file with the request body")


def add_contract_commands(app: typer.Typer) -> None:
    """Add `usage` and `change-orders` groups to the contracts app."""
    usage_app = typer.Typer(help="Read and record usage on a contract's usage-based obligations", no_args_is_help=True, cls=HelpfulGroup)
    change_orders_app = typer.Typer(help="Manage a contract's change orders", no_args_is_help=True, cls=HelpfulGroup)
    app.add_typer(usage_app, name="usage")
    app.add_typer(change_orders_app, name="change-orders")

    @usage_app.command("list")
    def usage_list(
        contract_id: int = ContractId,
        updated_after: str | None = UpdatedAfter,
        updated_before: str | None = UpdatedBefore,
        output: str = Format,
    ) -> None:
        """List usage records for a contract."""
        params = {"updated_after": updated_after, "updated_before": updated_before}
        run_get(f"/contracts/{contract_id}/usage/", resource="contract-usage", output=output, params={k: v for k, v in params.items() if v is not None})

    @usage_app.command("upsert")
    def usage_upsert(contract_id: int = ContractId, file: Path = JsonFile, output: str = Format) -> None:
        """Create or update usage records from a JSON file with an `items` array."""
        run_post(f"/contracts/{contract_id}/usage/bulk-upsert/", resource="contract-usage", output=output, body=load_json_file(file))

    @change_orders_app.command("list")
    @with_list_filters(ROUTE_TO_EXTRA_FILTERS["contracts/{contract_id}/change-orders"])
    def change_orders_list(
        contract_id: int = ContractId,
        limit: int = Limit,
        offset: int = Offset,
        all_pages: bool = AllPages,
        search: str | None = Search,
        status: str | None = Status,
        output: str = Format,
        filter_values: FilterValues | None = None,
    ) -> None:
        """List change orders on a contract."""
        run_list(
            f"contracts/{contract_id}/change-orders",
            resource="contract-change-order",
            resume_flags={"search": "--search", "status": "--status"},
            limit=limit,
            offset=offset,
            all_pages=all_pages,
            output=output,
            search=search,
            status=status,
            extra=filter_values,
        )

    @change_orders_app.command("get")
    def change_orders_get(contract_id: int = ContractId, change_order_id: int = typer.Argument(help="Change order ID"), output: str = Format) -> None:
        """Get a change order."""
        run_get(f"/contracts/{contract_id}/change-orders/{change_order_id}/", resource="contract-change-order", output=output)

    @change_orders_app.command("create")
    def change_orders_create(contract_id: int = ContractId, file: Path = JsonFile, output: str = Format) -> None:
        """Create a change order from a JSON file."""
        run_post(f"/contracts/{contract_id}/change-orders/", resource="contract-change-order", output=output, body=load_json_file(file))

    @change_orders_app.command("update")
    def change_orders_update(
        contract_id: int = ContractId,
        change_order_id: int = typer.Argument(help="Change order ID"),
        file: Path = JsonFile,
        output: str = Format,
    ) -> None:
        """Replace a change order with the contents of a JSON file."""
        run_put(f"/contracts/{contract_id}/change-orders/{change_order_id}/", resource="contract-change-order", output=output, body=load_json_file(file))
