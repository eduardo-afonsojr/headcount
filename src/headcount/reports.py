"""Read JUnit XML reports into a flat list of test executions."""

from __future__ import annotations

import glob
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

from .naming import make_id

PASS = "pass"
FAIL = "fail"
SKIP = "skip"

_FAILED_TAGS = {"failure", "error"}
_SKIPPED_TAGS = {"skipped"}

_GLOB_CHARS = set("*?[")


class ReportError(Exception):
    """A report path or file that cannot be used."""


@dataclass(frozen=True)
class Execution:
    """One run of one test, as a report records it."""

    test_id: str
    outcome: str  # PASS, FAIL or SKIP
    source: str


def expand_paths(arguments: Iterable[str]) -> list[Path]:
    """Report files named by the arguments: files, directories (searched for *.xml) or globs.

    An argument may hold several paths, one per line, so a multi-line GitHub Actions
    input can be passed through as a single argument.
    """
    files: list[Path] = []
    for argument in arguments:
        for raw in argument.splitlines():
            entry = raw.strip()
            if not entry:
                continue
            files.extend(_expand_one(entry))
    unique = sorted(set(files), key=lambda p: str(p))
    return unique


def _expand_one(entry: str) -> list[Path]:
    path = Path(entry)
    if path.is_dir():
        return sorted(p for p in path.rglob("*.xml") if p.is_file())
    if path.is_file():
        return [path]
    if _GLOB_CHARS & set(entry):
        matches = [Path(m) for m in glob.glob(entry, recursive=True)]
        found: list[Path] = []
        for match in matches:
            found.extend(_expand_one(str(match)) if match.is_dir() else [match])
        if found:
            return found
        raise ReportError(f"No report files match {entry!r}.")
    raise ReportError(f"Report path {entry!r} does not exist.")


def read_reports(files: Iterable[Path]) -> tuple[list[Execution], list[Path]]:
    """All executions in the given files, and the files that were not JUnit XML."""
    executions: list[Execution] = []
    ignored: list[Path] = []
    for file in files:
        found = parse_report(file)
        if found is None:
            ignored.append(file)
        else:
            executions.extend(found)
    return executions, ignored


def parse_report(file: Path) -> list[Execution] | None:
    """The executions in one report, or None when the file is XML of another kind."""
    data = file.read_bytes()
    # JUnit XML never needs entity declarations, and refusing them rules out entity-expansion bombs.
    if b"<!ENTITY" in data:
        raise ReportError(f"{file}: refusing to read a report that declares XML entities.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ReportError(f"{file}: not well-formed XML ({error}).") from error
    if _local(root.tag) not in ("testsuites", "testsuite"):
        return None
    source = os.fspath(file)
    executions: list[Execution] = []
    for suite, cases in _suites(root):
        executions.extend(_suite_executions(root, suite, cases, source))
    return executions


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _suites(root: ET.Element) -> Iterator[tuple[ET.Element, list[ET.Element]]]:
    """Each suite element with the test cases directly inside it."""
    stack = [root]
    while stack:
        element = stack.pop()
        cases = [child for child in element if _local(child.tag) == "testcase"]
        if cases:
            yield element, cases
        # Reversed so suites come out in document order.
        stack.extend(child for child in reversed(element) if _local(child.tag) in ("testsuites", "testsuite"))


def _outcome(case: ET.Element) -> str:
    # Surefire records reruns inside the one <testcase>: <rerunFailure> next to <failure>
    # when every rerun failed, <flakyFailure> alone when a rerun passed. Either way it is
    # one run, and only <failure>/<error> decide that it failed.
    tags = {_local(child.tag) for child in case}
    if tags & _FAILED_TAGS:
        return FAIL
    if tags & _SKIPPED_TAGS:
        return SKIP
    return PASS


def _is_pytest(root: ET.Element, suite: ET.Element) -> bool:
    if root.get("name") == "pytest tests" or suite.get("name") == "pytest":
        return True
    for element in suite.iter():
        if (element.get("type") or "").startswith("pytest."):
            return True
    return False


def _suite_executions(root: ET.Element, suite: ET.Element, cases: list[ET.Element], source: str) -> list[Execution]:
    suite_name = suite.get("name") or ""
    attempts: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for case in cases:
        classname = case.get("classname") or case.get("class") or suite_name
        name = case.get("name") or "(unnamed)"
        attempts.setdefault((classname, name), []).append((make_id(classname, name), _outcome(case)))

    pytest_suite = _is_pytest(root, suite)
    executions: list[Execution] = []
    for runs in attempts.values():
        for test_id, outcome in _drop_retry_attempts(runs, pytest_suite):
            executions.append(Execution(test_id, outcome, source))
    return executions


def _drop_retry_attempts(runs: list[tuple[str, str]], pytest_suite: bool) -> list[tuple[str, str]]:
    """Leave out the earlier attempts of a retried test, so a retry does not count as a run.

    A test case that appears more than once under the exact same name in one suite is
    either repeated on purpose (TestNG invocationCount, a @Factory, two JUnit 5
    parametrized methods whose invocations Gradle names alike) or retried. The formats
    tell them apart only in part:

    - pytest gives each test a unique node id, so a repeat can only be a rerun, and
      pytest-rerunfailures writes the earlier attempts with no outcome marker. Only the
      last attempt counts.
    - Gradle's test-retry plugin writes each attempt; the earlier ones failed. A failed
      attempt that a later one of the same name follows is a retry.
    - TestNG's retry analyzer marks earlier attempts as skipped, and Surefire folds
      reruns into one <testcase>; both are handled without this step.
    """
    if len(runs) < 2:
        return runs
    if pytest_suite:
        return runs[-1:]
    return [run for index, run in enumerate(runs) if not (run[1] == FAIL and index < len(runs) - 1)]
