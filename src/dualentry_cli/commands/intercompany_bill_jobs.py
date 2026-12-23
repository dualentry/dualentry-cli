"""Jobs that create bills from intercompany invoices, or post draft bills."""

from __future__ import annotations

import time
from typing import Annotated

import typer

from dualentry_cli.cli import HelpfulGroup
from dualentry_cli.client import APIError
from dualentry_cli.commands import AllPages, Format, Limit, Offset, csv_ints_option
from dualentry_cli.commands.actions import run_get, run_list
from dualentry_cli.output import format_output

_PATH = "/intercompany-bill-jobs/"
_RESOURCE = "intercompany-bill-job"
_TERMINAL = frozenset({"completed", "failed"})
_ERRORS = {
    402: "Intercompany bill jobs require the bills subscription for your organization.",
    403: (
        "Access denied. Check your credentials and permissions: creating bills needs invoice view and bill create access; posting bills (also with --post) needs bill view and edit access."
    ),
    404: "Not found. An ID does not exist, or you do not have access to its company.",
}

JobId = typer.Argument(help="Job ID from create, post-bills or list")


class IntercompanyBillJobGroup(HelpfulGroup):
    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except APIError as exc:
            if exc.status_code in _ERRORS:
                raise APIError(exc.status_code, _ERRORS[exc.status_code]) from exc
            raise


app = typer.Typer(help="Create bills from intercompany invoices, and post draft bills, in bulk", no_args_is_help=True, cls=IntercompanyBillJobGroup)


def _start_job(path: str, body: dict, *, output: str) -> None:
    from dualentry_cli.main import get_client

    data = get_client().post(path, json=body)
    if output == "json":
        format_output(data, fmt=output)
        return
    job_id = data["job_id"]
    typer.secho(f"Started job {job_id}.", fg=typer.colors.GREEN)
    typer.echo(f"See the result with: dualentry intercompany-bill-jobs wait {job_id}")


@app.command("create")
def create_job(
    invoice_ids: Annotated[list[int], csv_ints_option("--invoice-id", help_text="Invoice ID(s), comma-separated: the internal_id of each invoice, not its number")],
    post: bool = typer.Option(False, "--post", help="Also post each bill. Without it, the bills stay drafts"),
    output: str = Format,
):
    """
    Start a job that creates a bill from each intercompany invoice.

    The job runs in the background. Use `wait` or `get` to see the result.
    With --post, a bill that needs approval stays a draft until it is approved.
    """
    _start_job(_PATH, {"invoice_ids": invoice_ids, "post": post}, output=output)


@app.command("post-bills")
def post_bills(
    bill_ids: Annotated[list[int], csv_ints_option("--bill-id", help_text="Bill ID(s), comma-separated: the internal_id of each bill, not its number")],
    output: str = Format,
):
    """
    Start a job that posts draft bills.

    The job runs in the background and skips bills that are not drafts.
    Use `wait` or `get` to see the result.
    A bill that needs approval stays a draft until it is approved.
    """
    _start_job(f"{_PATH}post_bills/", {"bill_ids": bill_ids}, output=output)


@app.command("list")
def list_jobs(limit: int = Limit, offset: int = Offset, all_pages: bool = AllPages, output: str = Format):
    """List intercompany bill jobs, newest first."""
    run_list(_PATH, resource=_RESOURCE, limit=limit, offset=offset, all_pages=all_pages, output=output)


@app.command("get")
def get_job(job_id: int = JobId, output: str = Format):
    """Get a job with its counts and the result of each invoice or bill."""
    run_get(f"{_PATH}{job_id}/", resource=_RESOURCE, output=output)


@app.command("wait")
def wait_job(
    job_id: int = JobId,
    interval: float = typer.Option(5.0, "--interval", min=0.5, help="Seconds between status polls"),
    timeout: float = typer.Option(1800.0, "--timeout", min=1.0, help="Give up after this many seconds (default 30 minutes)"),
    output: str = Format,
):
    """
    Poll a job until it finishes, then show the result.

    Exit 0 when the job completes, also if it skipped some invoices or bills.
    Exit 1 when the job or one of its invoices or bills failed, or the timeout elapses.
    """
    from dualentry_cli.main import get_client

    client = get_client()
    deadline = time.monotonic() + timeout
    while True:
        job = client.get(f"{_PATH}{job_id}/")
        status = job["status"]
        if status in _TERMINAL:
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            typer.secho(f"Timed out after {timeout:.0f}s waiting for job {job_id} (last status: {status}). The job is still running.", fg=typer.colors.RED, err=True)
            format_output(job, resource=_RESOURCE, fmt=output)
            raise typer.Exit(code=1)
        pause = min(interval, remaining)
        typer.secho(f"Job {job_id} is {status}; next poll in {pause:.0f}s ({remaining:.0f}s left)", err=True)
        time.sleep(pause)

    format_output(job, resource=_RESOURCE, fmt=output)
    if status == "failed" or job["failed_count"]:
        raise typer.Exit(code=1)
