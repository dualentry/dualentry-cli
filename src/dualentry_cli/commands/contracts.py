"""Contract commands the CRUD factory does not cover: sub-resources and the schedule preview."""

from __future__ import annotations

from pathlib import Path

import typer

from dualentry_cli.cli import HelpfulGroup
from dualentry_cli.commands import AllPages, FilterValues, Format, Limit, Offset, Search, Status, UpdatedAfter, UpdatedBefore, with_list_filters
from dualentry_cli.commands.actions import load_json_file, run_get, run_list, run_post, run_put, show
from dualentry_cli.commands.extra_filters import ROUTE_TO_EXTRA_FILTERS

ContractId = typer.Argument(help="Contract ID")
JsonFile = typer.Option(..., "--file", "-f", help="JSON file with the request body")


def add_contract_commands(app: typer.Typer) -> None:
    """Add the contract sub-resource groups and `preview-schedule` to the contracts app."""
    usage_app = typer.Typer(help="Read and record usage on a contract's usage-based obligations", no_args_is_help=True, cls=HelpfulGroup)
    change_orders_app = typer.Typer(help="Manage a contract's change orders", no_args_is_help=True, cls=HelpfulGroup)
    milestones_app = typer.Typer(help="Read and complete a contract's milestones", no_args_is_help=True, cls=HelpfulGroup)
    terminations_app = typer.Typer(help="Terminate a contract, or cancel its termination", no_args_is_help=True, cls=HelpfulGroup)
    app.add_typer(usage_app, name="usage")
    app.add_typer(change_orders_app, name="change-orders")
    app.add_typer(milestones_app, name="milestones")
    app.add_typer(terminations_app, name="terminations")

    @app.command("preview-schedule")
    def preview_schedule(
        file: Path = typer.Option(..., "--file", "-f", help="JSON file with a contract, as for `contracts create`"),
        include_tax: bool = typer.Option(False, "--include-tax", help="Include tax in the billing schedule amounts"),
        output: str = Format,
    ) -> None:
        """Preview the billing and revenue schedules of a contract without saving it."""
        from dualentry_cli.main import get_client

        params = {"include_tax": "true"} if include_tax else None
        data = get_client().post("/contracts/actions/preview_schedule/", json=load_json_file(file), params=params)
        show(data, resource="contract-schedule-preview", output=output)

    @milestones_app.command("list")
    @with_list_filters(ROUTE_TO_EXTRA_FILTERS["contracts/{contract_id}/milestones"])
    def milestones_list(
        contract_id: int = ContractId,
        limit: int = Limit,
        offset: int = Offset,
        all_pages: bool = AllPages,
        output: str = Format,
        filter_values: FilterValues | None = None,
    ) -> None:
        """List the milestones of a contract."""
        run_list(
            f"contracts/{contract_id}/milestones",
            resource="contract-milestone",
            command=["contracts", "milestones", "list", str(contract_id)],
            limit=limit,
            offset=offset,
            all_pages=all_pages,
            output=output,
            extra=filter_values,
        )

    @milestones_app.command("complete")
    def milestones_complete(
        contract_id: int = ContractId,
        milestone_id: int = typer.Argument(help="Milestone ID"),
        date: str = typer.Option(..., "--date", help="Completion date (YYYY-MM-DD). Revenue is recognized on this date"),
        output: str = Format,
    ) -> None:
        """Mark a milestone of an active contract complete."""
        run_post(f"/contracts/{contract_id}/milestones/{milestone_id}/complete/", resource="contract-milestone", output=output, body={"date": date})

    @terminations_app.command("list")
    @with_list_filters(ROUTE_TO_EXTRA_FILTERS["contracts/{contract_id}/terminations"])
    def terminations_list(
        contract_id: int = ContractId,
        limit: int = Limit,
        offset: int = Offset,
        all_pages: bool = AllPages,
        search: str | None = Search,
        status: str | None = Status,
        output: str = Format,
        filter_values: FilterValues | None = None,
    ) -> None:
        """List the terminations of a contract, archived terminations included."""
        run_list(
            f"contracts/{contract_id}/terminations",
            resource="contract-termination",
            resume_flags={"search": "--search", "status": "--status"},
            command=["contracts", "terminations", "list", str(contract_id)],
            limit=limit,
            offset=offset,
            all_pages=all_pages,
            output=output,
            search=search,
            status=status,
            extra=filter_values,
        )

    @terminations_app.command("get")
    def terminations_get(contract_id: int = ContractId, termination_id: int = typer.Argument(help="Termination ID"), output: str = Format) -> None:
        """Get a termination of a contract."""
        run_get(f"/contracts/{contract_id}/terminations/{termination_id}/", resource="contract-termination", output=output)

    @terminations_app.command("create")
    def terminations_create(contract_id: int = ContractId, file: Path = JsonFile, output: str = Format) -> None:
        """Terminate an active or completed contract from a JSON file with termination_type and termination_date."""
        run_post(f"/contracts/{contract_id}/terminations/", resource="contract-termination", output=output, body=load_json_file(file))

    @terminations_app.command("delete")
    def terminations_delete(contract_id: int = ContractId, termination_id: int = typer.Argument(help="Termination ID"), output: str = Format) -> None:
        """Archive a termination to cancel it. DualEntry reverses the entries of the termination."""
        from dualentry_cli.main import get_client

        show(get_client().delete(f"/contracts/{contract_id}/terminations/{termination_id}/"), resource="contract-termination", output=output)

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
            command=["contracts", "change-orders", "list", str(contract_id)],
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
