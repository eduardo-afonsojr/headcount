"""Command line: headcount snapshot | check | update."""

from __future__ import annotations

import argparse
import os
import shlex
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .allowlist import parse_allowlist
from .compare import compare
from .inventory import FOLD_FORKS, Entry, Inventory, InventoryError, format_inventory, parse_inventory, summarize
from .render import annotations, check_markdown, check_text, update_text
from .reports import ReportError, expand_paths, read_reports

DEFAULT_INVENTORY = "test-inventory.txt"

EXIT_OK = 0
EXIT_LOSSES = 1
EXIT_ERROR = 2
EXIT_BROKEN_PIPE = 128 + 13  # what a shell reports for a process killed by SIGPIPE


def main(argv: Sequence[str] | None = None) -> int:
    # Test ids can hold any character; a console that cannot print one must not crash the check.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        code = args.handler(args)
        sys.stdout.flush()  # a short output is still buffered here; a closed pipe shows up now
        return code
    except BrokenPipeError:
        # The reader went away, as in `headcount check ... | head`. Stop quietly, like other
        # command-line tools, and keep Python from failing again when it flushes at exit.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return EXIT_BROKEN_PIPE
    except (ReportError, InventoryError) as error:
        print(f"headcount: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    except OSError as error:
        print(f"headcount: error: {error}", file=sys.stderr)
        return EXIT_ERROR


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="headcount",
        description="Fail CI when tests silently stop running. Compares JUnit XML reports "
        "with a committed inventory of which tests ran and how often.",
    )
    parser.add_argument("--version", action="version", version=f"headcount {__version__}")
    commands = parser.add_subparsers(title="commands", required=True, metavar="COMMAND")

    reports = argparse.ArgumentParser(add_help=False)
    reports.add_argument(
        "reports",
        nargs="+",
        metavar="REPORT",
        help="JUnit XML file, directory (searched for *.xml) or glob. An argument may list several, one per line.",
    )
    reports.add_argument("-v", "--verbose", action="store_true", help="list the report files read and ignored")

    snapshot = commands.add_parser(
        "snapshot", parents=[reports], help="print the inventory of the given reports",
        description="Print the inventory of the given reports, to create the first one.",
    )
    snapshot.add_argument("-o", "--output", default="-", help="write to this file instead of standard output")
    snapshot.add_argument("--fold-forks", action="store_true", help=_FOLD_FORKS_HELP)
    snapshot.set_defaults(handler=_snapshot)

    check = commands.add_parser(
        "check", parents=[reports], help="fail when a recorded test stopped running",
        description="Compare the reports with the inventory. Exit 1 when a recorded test is missing, "
        "is now skipped on every run, or ran fewer times than recorded. New tests and higher counts pass.",
    )
    check.add_argument("-i", "--inventory", default=DEFAULT_INVENTORY, help=f"inventory file (default: {DEFAULT_INVENTORY})")
    check.add_argument("-a", "--allowlist", help="file of test id patterns whose run count may change")
    check.add_argument("--summary", metavar="FILE", help="append a Markdown summary to FILE, e.g. $GITHUB_STEP_SUMMARY")
    check.add_argument("--annotations", action="store_true", help="print GitHub Actions error annotations")
    check.add_argument("--github-output", metavar="FILE", help="append step outputs to FILE, e.g. $GITHUB_OUTPUT")
    check.set_defaults(handler=_check)

    update = commands.add_parser(
        "update", parents=[reports], help="rewrite the inventory from the reports",
        description="Rewrite the inventory from the reports and list what changed. "
        "Commit the result after reading the diff.",
    )
    update.add_argument("-i", "--inventory", default=DEFAULT_INVENTORY, help=f"inventory file (default: {DEFAULT_INVENTORY})")
    folding = update.add_mutually_exclusive_group()
    folding.add_argument("--fold-forks", dest="fold_forks", action="store_true", default=None, help=_FOLD_FORKS_HELP)
    folding.add_argument("--no-fold-forks", dest="fold_forks", action="store_false", help="stop folding fork counts")
    update.set_defaults(handler=_update)
    return parser


_FOLD_FORKS_HELP = (
    "for builds where each fork runs the whole suite: divide each report directory's run "
    "counts by their greatest common divisor, then the combined counts by theirs. Recorded "
    "in the inventory, so check applies it too"
)


def _current_entries(args: argparse.Namespace, fold_forks: bool) -> dict[str, Entry]:
    files = expand_paths(args.reports)
    if not files:
        raise ReportError("No report files found in: " + ", ".join(_report_args(args)))
    executions, ignored = read_reports(files)
    if args.verbose:
        for file in files:
            note = " (not JUnit XML, ignored)" if file in ignored else ""
            print(f"headcount: read {file}{note}", file=sys.stderr)
    if not executions:
        raise ReportError(
            f"No test cases in {len(files)} report file(s). Did the tests run, and do the paths point at their reports?"
        )
    return summarize(executions, fold_forks=fold_forks)


def _report_args(args: argparse.Namespace) -> list[str]:
    return [line.strip() for argument in args.reports for line in argument.splitlines() if line.strip()]


def _command_hint(command: str, args: argparse.Namespace, inventory: str) -> str:
    words = ["headcount", command, *_report_args(args)]
    if inventory != DEFAULT_INVENTORY:
        words += ["--inventory", inventory]
    return " ".join(shlex.quote(word) for word in words)


def _read_inventory(path: Path) -> Inventory:
    return parse_inventory(path.read_text(encoding="utf-8"), str(path))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _snapshot(args: argparse.Namespace) -> int:
    entries = _current_entries(args, args.fold_forks)
    text = format_inventory(entries, [FOLD_FORKS] if args.fold_forks else [])
    if args.output == "-":
        sys.stdout.write(text)
    else:
        _write(Path(args.output), text)
        print(f"headcount: wrote {args.output} ({len(entries)} tests).", file=sys.stderr)
    return EXIT_OK


def _check(args: argparse.Namespace) -> int:
    path = Path(args.inventory)
    if not path.is_file():
        raise InventoryError(
            f"Inventory {path} not found. Create it from a full test run with:\n"
            f"  {_command_hint('update', args, args.inventory)}\n"
            "then commit it."
        )
    inventory = _read_inventory(path)
    rules = []
    if args.allowlist:
        allowlist = Path(args.allowlist)
        rules = parse_allowlist(allowlist.read_text(encoding="utf-8"), str(allowlist))

    current = _current_entries(args, inventory.fold_forks)
    result = compare(inventory.entries, current, rules)
    hint = _command_hint("update", args, args.inventory)

    sys.stdout.write(check_text(result, hint))
    if args.annotations:
        for line in annotations(result, args.inventory):
            print(line)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as handle:
            handle.write(check_markdown(result, hint, args.inventory))
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as handle:
            handle.write(f"losses={len(result.losses)}\n")
            handle.write(f"new-tests={len(result.new_tests)}\n")
            handle.write(f"stale={'true' if result.stale else 'false'}\n")
    return EXIT_OK if result.passed else EXIT_LOSSES


def _update(args: argparse.Namespace) -> int:
    path = Path(args.inventory)
    old: Inventory | None = None
    if path.is_file():
        try:
            old = _read_inventory(path)
        except InventoryError as error:
            print(f"headcount: {error}\nheadcount: rebuilding the inventory from scratch.", file=sys.stderr)
    fold_forks = args.fold_forks if args.fold_forks is not None else bool(old and old.fold_forks)
    current = _current_entries(args, fold_forks)
    _write(path, format_inventory(current, [FOLD_FORKS] if fold_forks else []))
    before = compare(old.entries, current) if old is not None else None
    sys.stdout.write(update_text(str(path), before, len(current)))
    return EXIT_OK
