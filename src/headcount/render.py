"""Text, Markdown and GitHub annotation output for a comparison result."""

from __future__ import annotations

from typing import Iterable, Sequence

from .compare import FEWER_RUNS, MISSING, NEWLY_SKIPPED, Change, Loss, Result
from .inventory import Entry

HEADINGS = {
    MISSING: "Did not run",
    NEWLY_SKIPPED: "Skipped on every run",
    FEWER_RUNS: "Ran fewer times than recorded",
}

TEXT_LIST_LIMIT = 25
MARKDOWN_ROW_LIMIT = 200
ANNOTATION_LIMIT = 20


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _limited(lines: Sequence[str], limit: int) -> list[str]:
    if len(lines) <= limit:
        return list(lines)
    return list(lines[:limit]) + [f"... and {len(lines) - limit} more"]


# --- text -----------------------------------------------------------------------------


def check_text(result: Result, update_hint: str) -> str:
    out: list[str] = []
    if result.passed:
        covered = len(result.allowed)
        if covered:
            headline = (
                f"headcount: OK. {result.recorded_count - covered} of "
                f"{_plural(result.recorded_count, 'recorded test')} ran as recorded; "
                f"the allowlist covers the other {covered}"
            )
        else:
            headline = f"headcount: OK. All {_plural(result.recorded_count, 'recorded test')} ran as recorded"
        out.append(f"{headline} ({_plural(result.current_count, 'test')} in the reports).")
    else:
        out.append(
            f"headcount: FAILED. {len(result.losses)} of {_plural(result.recorded_count, 'recorded test')} "
            "did not run as recorded."
        )
        for kind in (MISSING, NEWLY_SKIPPED, FEWER_RUNS):
            losses = [loss for loss in result.losses if loss.kind == kind]
            if losses:
                out.append("")
                out.append(f"{HEADINGS[kind]} ({len(losses)}):")
                out.extend(f"  {loss.test_id}  {loss.describe()}" for loss in losses)

    out.extend(_text_section(
        "Allowed by the allowlist",
        [f"{loss.test_id}  {loss.describe()}  [line {rule.line}: {rule}]" for loss, rule in result.allowed],
    ))
    out.extend(_text_section(
        "New tests, not in the inventory yet",
        _limited([f"{c.test_id}  ({c.current})" for c in result.new_tests], TEXT_LIST_LIMIT),
        count=len(result.new_tests),
    ))
    out.extend(_text_section(
        "Ran more times than recorded",
        _limited([f"{c.test_id}  {c.recorded} -> {c.current}" for c in result.more_runs], TEXT_LIST_LIMIT),
        count=len(result.more_runs),
    ))
    out.extend(_text_section(
        "Running again after being skipped",
        [f"{c.test_id}  {c.recorded} -> {c.current}" for c in result.now_running],
    ))
    out.extend(_text_section(
        "Allowlist entries that match no test (delete them)",
        [f"line {rule.line}: {rule}" for rule in result.unused_rules],
    ))
    if result.suggests_update:
        out.append("")
        out.append(f"If these changes are intended, run `{update_hint}` and commit the inventory.")
    return "\n".join(out) + "\n"


def _text_section(title: str, lines: Sequence[str], count: int | None = None) -> list[str]:
    if not lines:
        return []
    shown = len(lines) if count is None else count
    return ["", f"{title} ({shown}):"] + [f"  {line}" for line in lines]


def update_text(path: str, before: Result | None, total: int) -> str:
    out = [f"headcount: wrote {path} ({_plural(total, 'test')})."]
    if before is None:
        return "\n".join(out) + "\n"
    out.extend(_text_section("Removed", [loss.test_id for loss in before.losses if loss.kind == MISSING]))
    out.extend(_text_section(
        "Now skipped on every run",
        [f"{loss.test_id}  {loss.recorded} -> {loss.current}" for loss in before.losses if loss.kind == NEWLY_SKIPPED],
    ))
    out.extend(_text_section(
        "Fewer runs",
        [f"{loss.test_id}  {loss.recorded} -> {loss.current}" for loss in before.losses if loss.kind == FEWER_RUNS],
    ))
    changes: list[Change] = before.more_runs + before.now_running
    out.extend(_text_section("Added", [f"{c.test_id}  ({c.current})" for c in before.new_tests]))
    out.extend(_text_section("Changed", [f"{c.test_id}  {c.recorded} -> {c.current}" for c in changes]))
    if not before.stale:
        out.append("No test changed its status or run count.")
    else:
        out.append("")
        out.append("Read the diff before committing it: every removed line is a test that no longer runs.")
    return "\n".join(out) + "\n"


# --- Markdown -------------------------------------------------------------------------


def _code(text: str, in_table: bool = False) -> str:
    fence = "``" if "`" in text else "`"
    pad = " " if fence == "``" else ""
    if in_table:
        text = text.replace("|", "\\|")
    return f"{fence}{pad}{text}{pad}{fence}"


def _entry(entry: Entry | None) -> str:
    return "—" if entry is None else f"{entry.status} ×{entry.runs}"


def check_markdown(result: Result, update_hint: str, inventory_path: str) -> str:
    out: list[str] = []
    if result.passed and result.allowed:
        covered = len(result.allowed)
        out.append(
            f"### headcount: {result.recorded_count - covered} of "
            f"{_plural(result.recorded_count, 'recorded test')} ran, {covered} allowed by the allowlist"
        )
        out.append("")
        out.append(
            f"No test in {_code(inventory_path)} stopped running beyond what the allowlist permits. "
            f"The reports hold {_plural(result.current_count, 'test')}."
        )
    elif result.passed:
        out.append(f"### headcount: all {_plural(result.recorded_count, 'recorded test')} ran")
        out.append("")
        out.append(
            f"Every test in {_code(inventory_path)} ran at least as often as recorded. "
            f"The reports hold {_plural(result.current_count, 'test')}."
        )
    else:
        out.append(f"### headcount: {_plural(len(result.losses), 'test')} stopped running as recorded")
        out.append("")
        out.append(f"These tests are in {_code(inventory_path)} but did not run as recorded:")
        out.append("")
        out.extend(_loss_table(result.losses))

    if result.allowed:
        out.append("")
        out.append(_details(
            f"{_plural(len(result.allowed), 'change')} allowed by the allowlist",
            [f"- {_code(loss.test_id)}: {loss.describe()} (line {rule.line}: {_code(str(rule))})"
             for loss, rule in result.allowed],
        ))
    if result.new_tests:
        out.append("")
        out.append(_details(
            f"{_plural(len(result.new_tests), 'new test')}, not in the inventory yet",
            [f"- {_code(c.test_id)} ({_entry(c.current)})" for c in result.new_tests],
        ))
    if result.more_runs or result.now_running:
        changes = result.more_runs + result.now_running
        out.append("")
        out.append(_details(
            f"{_plural(len(changes), 'test')} ran more than recorded",
            [f"- {_code(c.test_id)}: {_entry(c.recorded)} → {_entry(c.current)}" for c in changes],
        ))
    if result.unused_rules:
        out.append("")
        out.append(_details(
            f"{_plural(len(result.unused_rules), 'allowlist entry')} match no test",
            [f"- line {rule.line}: {_code(str(rule))}" for rule in result.unused_rules],
        ))
    if result.suggests_update:
        out.append("")
        out.append(f"If these changes are intended, run {_code(update_hint)} and commit the inventory.")
    return "\n".join(out) + "\n"


def _loss_table(losses: Sequence[Loss]) -> list[str]:
    rows = ["| Problem | Test | Recorded | Now |", "| --- | --- | --- | --- |"]
    for loss in losses[:MARKDOWN_ROW_LIMIT]:
        rows.append(
            f"| {HEADINGS[loss.kind]} | {_code(loss.test_id, in_table=True)} "
            f"| {_entry(loss.recorded)} | {_entry(loss.current)} |"
        )
    if len(losses) > MARKDOWN_ROW_LIMIT:
        rows.append("")
        rows.append(f"... and {len(losses) - MARKDOWN_ROW_LIMIT} more. The job log lists them all.")
    return rows


def _details(summary: str, lines: Sequence[str]) -> str:
    body = _limited(lines, MARKDOWN_ROW_LIMIT)
    return "\n".join([f"<details><summary>{summary}</summary>", ""] + body + ["", "</details>"])


# --- GitHub workflow commands ---------------------------------------------------------


def _escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def annotations(result: Result, inventory_path: str) -> Iterable[str]:
    for loss in result.losses[:ANNOTATION_LIMIT]:
        message = f"{HEADINGS[loss.kind]}: {loss.test_id} {loss.describe()}"
        yield f"::error title=headcount::{_escape_data(message)}"
    hidden = len(result.losses) - ANNOTATION_LIMIT
    if hidden > 0:
        yield f"::error title=headcount::{hidden} more tests did not run as recorded; see the job log."
    for rule in result.unused_rules:
        yield f"::warning title=headcount::{_escape_data(f'Allowlist line {rule.line} matches no test: {rule}')}"
