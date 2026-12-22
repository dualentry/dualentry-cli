"""Tests for scripts/smoke_test.py."""

from __future__ import annotations

import importlib.util
import tarfile
from pathlib import Path

import pytest
import typer
import typer.main

# The script needs a pseudo-terminal, which Windows does not have. Skip this file there.
pytest.importorskip("pty")

_SPEC = importlib.util.spec_from_file_location("smoke_test", Path(__file__).resolve().parent.parent / "scripts" / "smoke_test.py")
smoke = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(smoke)

# pytest has threads from earlier tests when the terminal tests fork. The child calls exec at once.
pytestmark = pytest.mark.filterwarnings("ignore:This process .* is multi-threaded:DeprecationWarning")

FAKE_BINARY = """#!/bin/sh
case "$1" in
  --version) echo "dualentry-cli 1.2.3" ;;
  --broken) echo "boom" >&2; exit 3 ;;
esac
"""


@pytest.fixture
def fake_binary(tmp_path):
    path = tmp_path / "dualentry"
    path.write_text(FAKE_BINARY)
    path.chmod(0o755)
    return path


def _archive(tmp_path: Path, members: list[str]) -> Path:
    source = tmp_path / "source"
    for member in members:
        target = source / member
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(FAKE_BINARY)
        target.chmod(0o755)
    archive = tmp_path / "dualentry-test.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(source / "dualentry", arcname="dualentry")
    return archive


def test_group_paths_gives_the_root_then_each_group():
    root, sub, nested = typer.Typer(), typer.Typer(), typer.Typer()
    root.command("leaf")(lambda: None)
    sub.command("one")(lambda: None)
    nested.command("two")(lambda: None)
    sub.add_typer(nested, name="nested")
    root.add_typer(sub, name="sub")

    assert list(smoke.group_paths(typer.main.get_command(root))) == [(), ("sub",), ("sub", "nested")]


def test_build_checks_cover_the_cli():
    args = [check.args for check in smoke.build_checks("1.2.3")]

    assert ("--version",) in args
    assert ("--show-completion",) in args
    assert ("--help",) in args
    assert ("invoices", "--help") in args
    assert ("recurring", "invoices", "--help") in args
    # A command without subcommands has no entry.
    assert ("invoices", "list", "--help") not in args


def test_failure_is_none_when_the_check_passes(fake_binary):
    check = smoke.Check(("--version",), lambda out: out.strip() == "dualentry-cli 1.2.3", "the version")

    assert smoke.failure(fake_binary, check) is None


def test_failure_gives_the_exit_code_and_the_error_output(fake_binary):
    text = smoke.failure(fake_binary, smoke.Check(("--broken",), lambda _: True, "nothing"))

    assert "`dualentry --broken` exited with code 3" in text
    assert "boom" in text


def test_failure_when_the_output_is_wrong(fake_binary):
    check = smoke.Check(("--version",), lambda out: out.strip() == "dualentry-cli 9.9.9", "the output `dualentry-cli 9.9.9`")

    text = smoke.failure(fake_binary, check)

    assert "exited with code 0" in text
    assert "dualentry-cli 1.2.3" in text


def test_run_in_terminal_gives_the_exit_code_and_the_output():
    code, out = smoke.run_in_terminal(["sh", "-c", "echo hello; exit 3"])

    assert code == 3
    assert "hello" in out


def test_run_in_terminal_reports_a_command_that_does_not_exist(tmp_path):
    code, out = smoke.run_in_terminal(["no-such-command-of-this-test"])

    assert code == 127
    assert "no-such-command-of-this-test" in out
    # The child stopped. It did not go on as a second copy of the test run.
    assert tmp_path.exists()


def test_run_in_terminal_stops_a_command_that_does_not_end():
    code, out = smoke.run_in_terminal(["sh", "-c", "sleep 30"], timeout=0.5)

    assert code != 0
    assert "Stopped after 0.5 seconds." in out


def test_terminal_check_runs_the_binary(fake_binary):
    check = smoke.Check(("--version",), lambda out: "dualentry-cli 1.2.3" in out, "the version", in_terminal=True)

    assert smoke.failure(fake_binary, check) is None


def test_run_checks_gives_only_the_failures(fake_binary):
    checks = [
        smoke.Check(("--version",), lambda _: True, "the version"),
        smoke.Check(("--version",), lambda _: True, "the version", in_terminal=True),
        smoke.Check(("--broken",), lambda _: True, "nothing"),
    ]

    failures = smoke.run_checks(fake_binary, checks)

    assert len(failures) == 1
    assert "--broken" in failures[0]


def test_unpack_gives_the_executable(tmp_path):
    archive = _archive(tmp_path, ["dualentry/dualentry", "dualentry/_internal/base_library.zip"])
    dest = tmp_path / "dest"
    dest.mkdir()

    assert smoke.unpack(archive, dest) == dest / "dualentry" / "dualentry"


def test_unpack_stops_when_the_layout_is_wrong(tmp_path):
    archive = _archive(tmp_path, ["dualentry/dualentry"])
    dest = tmp_path / "dest"
    dest.mkdir()

    with pytest.raises(SystemExit, match="_internal"):
        smoke.unpack(archive, dest)
