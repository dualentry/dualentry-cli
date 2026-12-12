"""`customers merge` and `vendors merge`."""

from __future__ import annotations

from pathlib import Path

import typer

from dualentry_cli.commands import Format
from dualentry_cli.commands.actions import load_json_file, run_post


def add_merge_command(app: typer.Typer, *, party: str) -> None:
    """Add `merge`, which merges duplicate parties (customers or vendors) into one."""
    target_key, source_key = f"target_{party}_id", f"source_{party}_ids"

    @app.command("merge")
    def merge(
        target: int = typer.Option(..., "--target", help=f"ID of the {party} that stays. It keeps its ID, code and records"),
        source: list[int] = typer.Option(..., "--source", help=f"ID of a duplicate {party}; repeat the flag for several. The merge archives each one"),
        file: Path | None = typer.Option(None, "--file", "-f", help="JSON file with field_sources and custom_field_sources, which pick the value of each field"),
        output: str = Format,
    ) -> None:
        body = load_json_file(file) if file is not None else {}
        in_file = sorted({target_key, source_key} & set(body))
        if in_file:
            msg = f"set {', '.join(in_file)} with --target and --source, not in the file"
            raise typer.BadParameter(msg)
        body[target_key], body[source_key] = target, source
        run_post(f"/{party}s/merge/", resource=f"{party}-merge", output=output, body=body)

    merge.__doc__ = f"Merge duplicate {party}s into one {party}. Their records move to the {party} that stays. A merge cannot be undone."
