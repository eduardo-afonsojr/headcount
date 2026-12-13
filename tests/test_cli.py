"""The commands end to end, on real reports with tests taken out or skipped."""

import os
import shlex
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from headcount.cli import main

from .conftest import FIXTURES

SUREFIRE = FIXTURES / "surefire-junit5" / "TEST-sample.CalculatorTest.xml"
PYTEST = FIXTURES / "pytest" / "junit.xml"


def regress(source: Path, dest: Path, drop=(), skip=()) -> Path:
    """Copy a real report, removing the test cases named in drop and skipping those in skip."""
    tree = ET.parse(source)
    for suite in tree.getroot().iter():
        for case in [c for c in suite if c.tag == "testcase"]:
            name = case.get("name")
            if name in drop:
                suite.remove(case)
            elif name in skip:
                for child in list(case):
                    case.remove(child)
                ET.SubElement(case, "skipped", message="disabled")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tree.write(dest, encoding="utf-8", xml_declaration=True)
    return dest


@pytest.fixture
def inventory(tmp_path):
    path = tmp_path / "test-inventory.txt"
    assert main(["update", str(SUREFIRE), "--inventory", str(path)]) == 0
    return path


def test_snapshot_prints_the_inventory(capsys):
    assert main(["snapshot", str(SUREFIRE)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# headcount inventory")
    assert "sample.CalculatorTest#addCases(int, int, int)\tpass 3\n" in out


def test_snapshot_writes_a_file(tmp_path):
    target = tmp_path / "nested" / "inv.txt"
    assert main(["snapshot", str(SUREFIRE), "-o", str(target)]) == 0
    assert "sample.CalculatorTest#adds\tpass 1" in target.read_text(encoding="utf-8")


def test_check_passes_on_the_same_run(inventory, capsys):
    assert main(["check", str(SUREFIRE), "-i", str(inventory)]) == 0
    assert "headcount: OK. All 12 recorded tests ran as recorded" in capsys.readouterr().out


def test_check_fails_when_tests_stop_running(inventory, tmp_path, capsys):
    report = regress(
        SUREFIRE,
        tmp_path / "after" / "TEST-sample.CalculatorTest.xml",
        drop={"adds", "addCases(int, int, int)[3]"},
        skip={"subtracts"},
    )
    summary = tmp_path / "summary.md"
    outputs = tmp_path / "outputs.txt"
    code = main([
        "check", str(report.parent), "-i", str(inventory),
        "--summary", str(summary), "--annotations", "--github-output", str(outputs),
    ])
    out = capsys.readouterr().out
    assert code == 1
    assert "FAILED. 3 of 12 recorded tests did not run as recorded." in out
    assert "Did not run (1):\n  sample.CalculatorTest#adds  not in the reports (recorded: pass x1)" in out
    assert "Skipped on every run (1):\n  sample.CalculatorTest#subtracts" in out
    assert "sample.CalculatorTest#addCases(int, int, int)  ran 2 times, recorded 3 times" in out
    assert "::error title=headcount::Did not run: sample.CalculatorTest#adds" in out

    markdown = summary.read_text(encoding="utf-8")
    assert markdown.startswith("### headcount: 3 tests stopped running as recorded")
    assert "| Did not run | `sample.CalculatorTest#adds` | pass ×1 | — |" in markdown
    assert "| Ran fewer times than recorded | `sample.CalculatorTest#addCases(int, int, int)` | pass ×3 | pass ×2 |" in markdown
    assert outputs.read_text(encoding="utf-8") == "losses=3\nnew-tests=0\nstale=true\n"


def test_check_appends_to_an_existing_summary(inventory, tmp_path):
    summary = tmp_path / "summary.md"
    summary.write_text("earlier step\n", encoding="utf-8")
    assert main(["check", str(SUREFIRE), "-i", str(inventory), "--summary", str(summary)]) == 0
    text = summary.read_text(encoding="utf-8")
    assert text.startswith("earlier step\n### headcount: all 12 recorded tests ran")


def test_new_tests_and_extra_runs_pass(tmp_path, capsys):
    inventory = tmp_path / "inv.txt"
    smaller = regress(PYTEST, tmp_path / "before.xml", drop={"test_add", "test_add_cases[0-0-0]"})
    assert main(["update", str(smaller), "-i", str(inventory)]) == 0
    capsys.readouterr()
    assert main(["check", str(PYTEST), "-i", str(inventory)]) == 0
    out = capsys.readouterr().out
    assert "New tests, not in the inventory yet (1):\n  test_calculator#test_add  (pass x1)" in out
    assert "test_calculator#test_add_cases  pass x2 -> pass x3" in out


def test_allowlist_is_applied(inventory, tmp_path, capsys):
    report = regress(SUREFIRE, tmp_path / "r.xml", drop={"addCases(int, int, int)[3]"})
    allowlist = tmp_path / "allow.txt"
    allowlist.write_text("# Data-driven.\nsample.CalculatorTest#addCases*\noptional: gone.Test#*\n", encoding="utf-8")
    summary = tmp_path / "summary.md"
    assert main(["check", str(report), "-i", str(inventory), "-a", str(allowlist), "--summary", str(summary)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("headcount: OK. 11 of 12 recorded tests ran as recorded; the allowlist covers the other 1 (")
    assert "Allowed by the allowlist (1):" in out
    assert "[line 2: sample.CalculatorTest#addCases*]" in out
    assert "line 3: optional: gone.Test#*" in out
    assert "If these changes are intended" not in out
    markdown = summary.read_text(encoding="utf-8")
    assert markdown.startswith("### headcount: 11 of 12 recorded tests ran, 1 allowed by the allowlist\n")
    assert "If these changes are intended" not in markdown


def test_update_lists_what_changed(inventory, tmp_path, capsys):
    report = regress(SUREFIRE, tmp_path / "r.xml", drop={"adds"}, skip={"subtracts"})
    capsys.readouterr()
    assert main(["update", str(report), "-i", str(inventory)]) == 0
    out = capsys.readouterr().out
    assert "headcount: wrote" in out and "(11 tests)" in out
    assert "Removed (1):\n  sample.CalculatorTest#adds" in out
    assert "Now skipped on every run (1):\n  sample.CalculatorTest#subtracts  pass x1 -> skip x1" in out
    assert "sample.CalculatorTest#adds" not in inventory.read_text(encoding="utf-8")
    assert main(["check", str(report), "-i", str(inventory)]) == 0


def test_update_creates_the_inventory(tmp_path, capsys):
    path = tmp_path / "inv.txt"
    assert main(["update", str(PYTEST), "-i", str(path)]) == 0
    assert "(12 tests)" in capsys.readouterr().out
    assert path.read_text(encoding="utf-8").count("\n") == 12 + 2


def test_update_rebuilds_a_damaged_inventory(inventory, capsys):
    inventory.write_text(inventory.read_text(encoding="utf-8").replace("\tpass 1", " pass 1", 1), encoding="utf-8")
    assert main(["check", str(SUREFIRE), "-i", str(inventory)]) == 2
    assert "malformed line" in capsys.readouterr().err
    assert main(["update", str(SUREFIRE), "-i", str(inventory)]) == 0
    assert main(["check", str(SUREFIRE), "-i", str(inventory)]) == 0


def test_fold_forks_is_kept_in_the_inventory(tmp_path, capsys):
    reports = tmp_path / "reports"
    for fork in ("1", "2"):
        target = reports / fork / SUREFIRE.name
        target.parent.mkdir(parents=True)
        shutil.copy(SUREFIRE, target)
    inventory = tmp_path / "inv.txt"
    assert main(["update", str(reports), "-i", str(inventory), "--fold-forks"]) == 0
    text = inventory.read_text(encoding="utf-8")
    assert "# options: fold-forks" in text
    assert "sample.CalculatorTest#addCases(int, int, int)\tpass 3" in text
    # One fork's reports alone hold the same counts, and update keeps the option.
    assert main(["check", str(reports / "1"), "-i", str(inventory)]) == 0
    assert main(["update", str(reports), "-i", str(inventory)]) == 0
    assert "# options: fold-forks" in inventory.read_text(encoding="utf-8")


def test_missing_inventory_explains_how_to_create_it(tmp_path, capsys):
    assert main(["check", str(SUREFIRE), "-i", str(tmp_path / "inv.txt")]) == 2
    err = capsys.readouterr().err
    assert "not found" in err and "headcount update" in err


def test_no_test_cases_is_an_error(tmp_path, capsys):
    empty = tmp_path / "empty.xml"
    empty.write_text("<testsuites/>", encoding="utf-8")
    assert main(["snapshot", str(empty)]) == 2
    assert "No test cases" in capsys.readouterr().err


def test_missing_report_path_is_an_error(tmp_path, capsys):
    assert main(["snapshot", str(tmp_path / "nope")]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_update_hint_quotes_paths(inventory, tmp_path, capsys):
    report = regress(SUREFIRE, tmp_path / "with space" / "r.xml", drop={"adds"})
    assert main(["check", str(report), "-i", str(inventory)]) == 1
    expected = f"headcount update {shlex.quote(str(report))} --inventory {shlex.quote(str(inventory))}"
    assert expected in capsys.readouterr().out
    assert shlex.quote(str(report)).startswith("'")


@pytest.mark.skipif(sys.platform == "win32", reason="relies on POSIX pipe behaviour")
def test_a_reader_that_goes_away_is_not_an_error(inventory, tmp_path):
    report = regress(SUREFIRE, tmp_path / "r.xml", drop={"adds"})
    src = Path(__file__).resolve().parents[1] / "src"
    child = subprocess.Popen(
        [sys.executable, "-m", "headcount", "check", str(report), "-i", str(inventory)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, "PYTHONPATH": str(src)},
    )
    child.stdout.close()  # like `| head` exiting before headcount writes
    stderr = child.stderr.read()
    child.stderr.close()
    assert child.wait(timeout=60) == 141
    assert stderr == b""
