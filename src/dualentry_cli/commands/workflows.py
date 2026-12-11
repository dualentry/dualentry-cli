"""Workflow sub-resources the CRUD factory does not cover: execution states, approval actions, roles, versions."""

from __future__ import annotations

import typer

from dualentry_cli.cli import HelpfulGroup
from dualentry_cli.commands import AllPages, EndDate, FilterValues, Format, Limit, Offset, Search, StartDate, with_list_filters
from dualentry_cli.commands.actions import run_get, run_list
from dualentry_cli.commands.extra_filters import ROUTE_TO_EXTRA_FILTERS


def add_workflow_commands(app: typer.Typer) -> None:
    """Add `execution-states`, `actions`, `roles` and `versions` to the workflows app."""
    states_app = typer.Typer(help="Read workflow execution states (where each record is in its approval)", no_args_is_help=True, cls=HelpfulGroup)
    app.add_typer(states_app, name="execution-states")

    @states_app.command("list")
    @with_list_filters(ROUTE_TO_EXTRA_FILTERS["workflows/execution-states"])
    def states_list(
        limit: int = Limit,
        offset: int = Offset,
        all_pages: bool = AllPages,
        search: str | None = Search,
        workflow: int | None = typer.Option(None, "--workflow", help="Filter by workflow ID"),
        status: str | None = typer.Option(None, "--status", help="Filter by execution status"),
        record_type: str | None = typer.Option(None, "--record-type", help="Filter by record type, e.g. invoice"),
        output: str = Format,
        filter_values: FilterValues | None = None,
    ) -> None:
        """List workflow execution states."""
        run_list(
            "workflows/execution-states",
            resource="workflow-execution-state",
            resume_flags={"search": "--search", "workflow_id": "--workflow", "status": "--status", "record_type": "--record-type"},
            limit=limit,
            offset=offset,
            all_pages=all_pages,
            output=output,
            search=search,
            workflow_id=workflow,
            status=status,
            status_param="status",
            record_type=record_type,
            extra=filter_values,
        )

    @states_app.command("get")
    def states_get(state_id: int = typer.Argument(help="Execution state ID"), output: str = Format) -> None:
        """Get a workflow execution state."""
        run_get(f"/workflows/execution-states/{state_id}/", resource="workflow-execution-state", output=output)

    @states_app.command("actions")
    def states_actions(state_id: int = typer.Argument(help="Execution state ID"), output: str = Format) -> None:
        """List the approval actions taken on one execution state."""
        run_get(f"/workflows/execution-states/{state_id}/actions/", resource="workflow-approval-action", output=output)

    @app.command("actions")
    @with_list_filters(ROUTE_TO_EXTRA_FILTERS["workflows/actions"])
    def actions_list(
        limit: int = Limit,
        offset: int = Offset,
        all_pages: bool = AllPages,
        execution_state: int | None = typer.Option(None, "--execution-state", help="Filter by execution state ID"),
        record_type: str | None = typer.Option(None, "--record-type", help="Filter by record type, e.g. invoice"),
        action_type: str | None = typer.Option(None, "--action-type", help="Filter by action type, e.g. approved or rejected"),
        start_date: str | None = StartDate,
        end_date: str | None = EndDate,
        output: str = Format,
        filter_values: FilterValues | None = None,
    ) -> None:
        """List approval actions across workflows."""
        run_list(
            "workflows/actions",
            resource="workflow-approval-action",
            resume_flags={
                "workflow_execution_state_id": "--execution-state",
                "record_type": "--record-type",
                "action_type": "--action-type",
                "start_date": "--start-date",
                "end_date": "--end-date",
            },
            limit=limit,
            offset=offset,
            all_pages=all_pages,
            output=output,
            workflow_execution_state_id=execution_state,
            record_type=record_type,
            action_type=action_type,
            start_date=start_date,
            end_date=end_date,
            extra=filter_values,
        )

    @app.command("roles")
    def roles_list(output: str = Format) -> None:
        """List the roles workflow conditions can reference."""
        run_get("/workflows/roles/", resource="workflow-role", output=output)

    @app.command("versions")
    def versions_list(
        workflow_id: int = typer.Argument(help="Workflow ID"),
        include_snapshot: bool = typer.Option(False, "--include-snapshot", help="Include each version's full workflow definition"),
        output: str = Format,
    ) -> None:
        """List a workflow's version history."""
        params = {"include_snapshot": "true"} if include_snapshot else None
        run_get(f"/workflows/{workflow_id}/versions/", resource="workflow-version", output=output, params=params)
