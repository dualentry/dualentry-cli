"""
Run a built `dualentry` binary and fail when a basic command does not work.

Unit tests import the source, so they pass when the binary lacks a module.
This script starts the binary itself and runs `--version`, `--show-completion`,
and `--help` of the root command and of each command group.

Usage:
    uv run python scripts/smoke_test.py <binary-or-archive> [--expect-version X.Y.Z]

Give the path of the executable, or of a release archive (`dualentry-<target>.tar.gz`).
An archive must have the layout that install.sh and the Homebrew formula expect.
"""

from __future__ import annotations

import argparse
import os
import pty
import select
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

import typer.main

from dualentry_cli import __version__
from dualentry_cli.main import app

TIMEOUT_SECONDS = 60
WORKERS = 4


class Check(NamedTuple):
    """One run of the binary: its arguments, and the test of its output."""

    args: tuple[str, ...]
    passes: Callable[[str], bool]
    expected: str
    # Run under bash in a pseudo-terminal, as a user does.
    in_terminal: bool = False


def group_paths(command, prefix: tuple[str, ...] = ()) -> Iterator[tuple[str, ...]]:
    """The path of each command group, the root first. A group is a command that has subcommands."""
    yield prefix
    for name, sub in sorted(getattr(command, "commands", {}).items()):
        if hasattr(sub, "commands"):
            yield from group_paths(sub, (*prefix, name))


def build_checks(version: str) -> list[Check]:
    version_line = f"dualentry-cli {version}"
    checks = [
        Check(("--version",), lambda out: out.strip() == version_line, f"the output `{version_line}`"),
        # The CLI finds the shell from its parent processes. On macOS it reads them with `ps`,
        # which shows only the processes of a terminal. A CI job has no terminal.
        Check(("--show-completion",), lambda out: "_DUALENTRY_COMPLETE" in out, "a completion script", in_terminal=True),
    ]
    checks += [Check((*path, "--help"), lambda out: "Usage:" in out, "the usage text") for path in group_paths(typer.main.get_command(app))]
    return checks


def unpack(archive: Path, dest: Path) -> Path:
    """Extract a release archive and return the path of the executable in it."""
    subprocess.run(["tar", "-xzf", str(archive), "-C", str(dest)], check=True)
    binary = dest / "dualentry" / "dualentry"
    if not os.access(binary, os.X_OK) or not (dest / "dualentry" / "_internal").is_dir():
        raise SystemExit(f"{archive} does not contain the executable dualentry/dualentry and the folder dualentry/_internal.")
    return binary


def run_in_terminal(argv: list[str], timeout: float = TIMEOUT_SECONDS) -> tuple[int, str]:
    """Run a command in a new pseudo-terminal. Return its exit code and what it wrote to the terminal."""
    pid, fd = pty.fork()
    if pid == 0:
        # The child is a copy of this process. It must not go back into the code of the parent.
        try:
            os.execvp(argv[0], argv)  # noqa: S606
        except OSError as error:
            os.write(2, f"{argv[0]}: {error}\n".encode())
            os._exit(127)
    deadline = time.monotonic() + timeout
    chunks = []
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            # The terminal closes with its first process, and that stops the other processes in it.
            os.kill(pid, signal.SIGKILL)
            chunks.append(f"\nStopped after {timeout} seconds.".encode())
            break
        try:
            data = os.read(fd, 65536)
        except OSError:  # Linux gives an error, not an empty read, when the command closes the terminal.
            break
        if not data:
            break
        chunks.append(data)
    os.close(fd)
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status), b"".join(chunks).decode(errors="replace")


def failure(binary: Path, check: Check) -> str | None:
    """Run one check. Return a description of the failure, or None when the check passes."""
    command = " ".join(("dualentry", *check.args))
    if check.in_terminal:
        # `exit` keeps bash as the parent process of the binary.
        code, out = run_in_terminal(["bash", "-c", '"$0" "$@"; exit', str(binary), *check.args])
        err = ""
    else:
        try:
            result = subprocess.run([str(binary), *check.args], capture_output=True, text=True, timeout=TIMEOUT_SECONDS, stdin=subprocess.DEVNULL, check=False)
        except subprocess.TimeoutExpired:
            return f"`{command}` did not stop in {TIMEOUT_SECONDS} seconds."
        code, out, err = result.returncode, result.stdout, result.stderr
    if code == 0 and check.passes(out):
        return None
    output = (err.strip() or out.strip())[-2000:]
    return f"`{command}` exited with code {code}. Expected code 0 and {check.expected}.\n{output}"


def run_checks(binary: Path, checks: list[Check]) -> list[str]:
    # Start the terminal checks first: they fork, and a fork is not safe after the threads start.
    results = [failure(binary, check) for check in checks if check.in_terminal]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results += pool.map(lambda check: failure(binary, check), [check for check in checks if not check.in_terminal])
    return [text for text in results if text]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a built dualentry binary and fail when a basic command does not work.")
    parser.add_argument("target", type=Path, help="the executable, or a release archive (.tar.gz)")
    parser.add_argument("--expect-version", default=__version__, help="the version that --version must print (default: the version of the source)")
    args = parser.parse_args()

    checks = build_checks(args.expect_version)
    with tempfile.TemporaryDirectory() as tmp:
        binary = unpack(args.target, Path(tmp)) if args.target.name.endswith(".tar.gz") else args.target.resolve()
        failures = run_checks(binary, checks)

    for text in failures:
        print(f"FAIL: {text}\n")
    print(f"{len(checks) - len(failures)} of {len(checks)} commands work in {args.target}.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
