"""The inventory: what ran, per test id, and the text file it lives in.

One line per test, sorted, so the file diffs well in review:

    sample.CalculatorTest#addCases<TAB>pass 3

The status is the test's overall outcome: "fail" if any run failed, "skip" if every
run was skipped, "pass" otherwise. The count is the number of runs that executed
(passed or failed). For a test whose every run was skipped, it is the number of
skipped runs instead.
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from functools import reduce
from typing import Iterable, Mapping

from .reports import FAIL, PASS, SKIP, Execution

FOLD_FORKS = "fold-forks"
KNOWN_OPTIONS = {FOLD_FORKS}

_HEADER = (
    "# headcount inventory: one line per test, as <test id><TAB><status> <runs>.\n"
    "# Regenerate it with `headcount update`; edits by hand are checked like any other line.\n"
)
_OPTIONS_PREFIX = "# options:"
_LINE = re.compile(r"^(?P<id>.+)\t(?P<status>pass|fail|skip) (?P<runs>[1-9]\d*)$")


class InventoryError(Exception):
    """An inventory or allowlist file that cannot be read."""


@dataclass(frozen=True)
class Entry:
    status: str
    runs: int

    @property
    def ran(self) -> bool:
        return self.status != SKIP

    def __str__(self) -> str:
        return f"{self.status} x{self.runs}"


@dataclass
class Inventory:
    entries: dict[str, Entry]
    options: frozenset[str] = frozenset()

    @property
    def fold_forks(self) -> bool:
        return FOLD_FORKS in self.options


def summarize(executions: Iterable[Execution], fold_forks: bool = False) -> dict[str, Entry]:
    """Group executions by test id into inventory entries.

    With fold_forks, counts are folded twice. First each report directory's counts are
    divided by their greatest common divisor: a build tool writes each test task's
    reports to a directory of its own, and each task can run its own number of forks, so
    one divisor for a whole multi-module build would usually be 1. Then the combined
    counts are divided by theirs, for matrix legs that each ran the whole suite and
    whose reports sit in separate directories.

    Use it when each fork or matrix leg runs the whole suite, so that every raw count is
    the real count times a number of forks that depends on the machine. It also means
    that a test whose runs all drop by the same factor as the rest of its directory goes
    unnoticed, so leave it off unless the counts really are multiplied.
    """
    if not fold_forks:
        return _entries(executions)
    by_directory: dict[str, list[Execution]] = {}
    for execution in executions:
        by_directory.setdefault(os.path.dirname(execution.source), []).append(execution)
    merged: dict[str, Entry] = {}
    for group in by_directory.values():
        for test_id, entry in _fold(_entries(group)).items():
            merged[test_id] = _combine(merged[test_id], entry) if test_id in merged else entry
    return _fold(merged)


def _entries(executions: Iterable[Execution]) -> dict[str, Entry]:
    executed: dict[str, int] = {}
    skipped: dict[str, int] = {}
    failed: set[str] = set()
    for execution in executions:
        if execution.outcome == SKIP:
            skipped[execution.test_id] = skipped.get(execution.test_id, 0) + 1
            executed.setdefault(execution.test_id, 0)
        else:
            executed[execution.test_id] = executed.get(execution.test_id, 0) + 1
            if execution.outcome == FAIL:
                failed.add(execution.test_id)

    entries: dict[str, Entry] = {}
    for test_id, runs in executed.items():
        if runs == 0:
            entries[test_id] = Entry(SKIP, skipped[test_id])
        else:
            entries[test_id] = Entry(FAIL if test_id in failed else PASS, runs)
    return entries


def _fold(entries: dict[str, Entry]) -> dict[str, Entry]:
    if not entries:
        return entries
    divisor = reduce(math.gcd, (entry.runs for entry in entries.values()))
    if divisor == 1:
        return entries
    return {key: Entry(entry.status, entry.runs // divisor) for key, entry in entries.items()}


def _combine(one: Entry, other: Entry) -> Entry:
    """The entry of a test that ran in two report directories."""
    if one.ran and other.ran:
        status = FAIL if FAIL in (one.status, other.status) else PASS
        return Entry(status, one.runs + other.runs)
    if one.ran or other.ran:
        return one if one.ran else other
    return Entry(SKIP, one.runs + other.runs)


def format_inventory(entries: Mapping[str, Entry], options: Iterable[str] = ()) -> str:
    lines = [_HEADER.rstrip("\n")]
    chosen = sorted(set(options))
    if chosen:
        lines.append(f"{_OPTIONS_PREFIX} {' '.join(chosen)}")
    for test_id in sorted(entries):
        entry = entries[test_id]
        lines.append(f"{_escape(test_id)}\t{entry.status} {entry.runs}")
    return "\n".join(lines) + "\n"


def parse_inventory(text: str, name: str = "inventory") -> Inventory:
    """Read an inventory. A line that does not parse is an error, never skipped.

    Skipping a damaged line would make its test look like one that never existed, and
    the check that reports a lost test could then never report it.
    """
    entries: dict[str, Entry] = {}
    first_seen: dict[str, int] = {}
    options: set[str] = set()
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip("\r")
        if not line.strip():
            continue
        if line.startswith("#"):
            if line.startswith(_OPTIONS_PREFIX):
                found = set(line[len(_OPTIONS_PREFIX) :].split())
                unknown = found - KNOWN_OPTIONS
                if unknown:
                    raise InventoryError(f"{name}:{number}: unknown option(s): {', '.join(sorted(unknown))}.")
                options |= found
            continue
        match = _LINE.match(line)
        if not match:
            raise InventoryError(
                f"{name}:{number}: malformed line: {line!r}\n"
                "  Each line is a test id, a tab, then a status (pass, fail or skip), a space and a run count,\n"
                "  as in 'sample.CalculatorTest#adds\\tpass 1'. Rebuild the file with `headcount update`."
            )
        test_id = _unescape(match.group("id"))
        if test_id in first_seen:
            raise InventoryError(
                f"{name}:{number}: duplicate entry for {test_id!r} (first on line {first_seen[test_id]}).\n"
                "  Each test appears once. Rebuild the file with `headcount update`."
            )
        first_seen[test_id] = number
        entries[test_id] = Entry(match.group("status"), int(match.group("runs")))
    return Inventory(entries, frozenset(options))


def _escape(test_id: str) -> str:
    # A line starting with '#' is a comment, so an id that starts with '#' (or with the
    # escape character itself) gets a backslash in front.
    if test_id.startswith(("#", "\\")):
        return "\\" + test_id
    return test_id


def _unescape(text: str) -> str:
    if text.startswith("\\"):
        return text[1:]
    return text
