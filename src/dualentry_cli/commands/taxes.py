"""Tax calculation."""

from __future__ import annotations

from pathlib import Path

import typer

from dualentry_cli.commands import Format
from dualentry_cli.commands.actions import load_json_file, make_action_app, run_post

app = make_action_app("Calculate tax before you create a record")


@app.command("calculate")
def calculate(
    file: Path = typer.Option(..., "--file", "-f", help="JSON file with the transaction to calculate tax for"),
    output: str = Format,
) -> None:
    """Calculate the tax of a transaction without saving it."""
    run_post("/taxes/calculate/", resource="tax-calculation", output=output, body=load_json_file(file))
