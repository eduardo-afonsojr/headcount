"""Each producer's real report, read into the inventory headcount would record.

The sample suites behind these reports (tests/fixture-projects) cover the same cases:
plain, parametrized, repeated, skipped at compile time and at run time, failing,
retried until it passes, and nested.
"""

from pathlib import Path

import pytest

from headcount.inventory import Entry, summarize
from headcount.reports import ReportError, expand_paths, parse_report, read_reports

from .conftest import FIXTURES


def inventory_of(*paths: Path) -> dict:
    executions, ignored = read_reports(expand_paths([str(p) for p in paths]))
    assert ignored == []
    return {test_id: (entry.status, entry.runs) for test_id, entry in summarize(executions).items()}


def test_pytest():
    assert inventory_of(FIXTURES / "pytest" / "junit.xml") == {
        "pkg.test_util#test_in_package": ("pass", 1),
        "test_calculator#test_add": ("pass", 1),
        "test_calculator#test_add_cases": ("pass", 3),
        "test_calculator#test_tricky_ids": ("pass", 3),
        "test_calculator#test_divide": ("skip", 1),
        "test_calculator#test_runtime_skip": ("skip", 1),
        # pytest reports xfail as skipped: a test that starts to xfail stops counting as run.
        "test_calculator#test_known_bug": ("skip", 1),
        "test_calculator#test_fails": ("fail", 1),
        # pytest-rerunfailures writes every attempt as its own <testcase>; only the last counts.
        "test_calculator#test_flaky_passes_on_rerun": ("pass", 1),
        "test_calculator#test_flaky_never_passes": ("fail", 1),
        "test_calculator.TestNested#test_inside_class": ("pass", 1),
        "test_calculator.TestNested#test_param_in_class": ("pass", 2),
    }


def test_pytest_xunit1_gives_the_same_ids():
    assert inventory_of(FIXTURES / "pytest" / "junit-xunit1.xml") == inventory_of(FIXTURES / "pytest" / "junit.xml")


def test_maven_surefire_junit5():
    assert inventory_of(FIXTURES / "surefire-junit5") == {
        "sample.CalculatorTest#adds": ("pass", 1),
        # Surefire ignores @DisplayName and keeps the method name.
        "sample.CalculatorTest#subtracts": ("pass", 1),
        "sample.CalculatorTest#addCases(int, int, int)": ("pass", 3),
        "sample.CalculatorTest#notBlank(String)": ("pass", 2),
        "sample.CalculatorTest#sameArgumentsAsNotBlank(String)": ("pass", 1),
        "sample.CalculatorTest#repeated": ("pass", 3),
        "sample.CalculatorTest#dynamicChecks": ("pass", 2),
        "sample.CalculatorTest#divides": ("skip", 1),
        "sample.CalculatorTest#runtimeSkip": ("skip", 1),
        # <failure> plus two <rerunFailure>: one run, failed.
        "sample.CalculatorTest#fails": ("fail", 1),
        # <flakyFailure> alone: one run that passed on rerun.
        "sample.CalculatorTest#flakyPassesOnRetry": ("pass", 1),
        "sample.CalculatorTest$WhenNested#insideNested": ("pass", 1),
    }


def test_gradle_junit5():
    assert inventory_of(FIXTURES / "gradle-junit5") == {
        "sample.CalculatorTest#adds": ("pass", 1),
        # Gradle writes the @DisplayName instead of the method name.
        "sample.CalculatorTest#subtracts two numbers": ("pass", 1),
        # Gradle drops the method name of parametrized invocations ("[1] x" comes from two
        # methods here), so they are counted per class: addCases 3 + notBlank 2 +
        # sameArgumentsAsNotBlank 1 + the @RetryingTest attempt that passed.
        "sample.CalculatorTest#[N]": ("pass", 7),
        "sample.CalculatorTest#repetition N of M": ("pass", 3),
        "sample.CalculatorTest#checks one": ("pass", 1),
        "sample.CalculatorTest#checks two": ("pass", 1),
        "sample.CalculatorTest#divides": ("skip", 1),
        "sample.CalculatorTest#runtimeSkip": ("skip", 1),
        "sample.CalculatorTest#fails": ("fail", 1),
        "sample.CalculatorTest$WhenNested#insideNested": ("pass", 1),
    }


def test_gradle_testng():
    assert inventory_of(FIXTURES / "gradle-testng") == {
        "sample.CalculatorTest#adds": ("pass", 1),
        "sample.CalculatorTest#subtracts": ("pass", 1),
        "sample.CalculatorTest#addCases": ("pass", 3),
        # invocationCount = 3: the same name three times, each one a real run.
        "sample.CalculatorTest#repeated": ("pass", 3),
        "sample.CalculatorTest#runtimeSkip": ("skip", 1),
        "sample.CalculatorTest#fails": ("fail", 1),
        "sample.CalculatorTest#dependsOnFailure": ("skip", 1),
        # The retry analyzer reports the failed attempt as skipped, so it is not a run.
        "sample.CalculatorTest#flakyPassesOnRetry": ("pass", 1),
        # A @Factory with two instances: one name, two runs.
        "sample.FactoryTest#perInstance": ("pass", 2),
    }


def test_testng_junit_report_reporter():
    inventory = inventory_of(FIXTURES / "testng-junitreports")
    # TestNG's own reporter also lists @Test(enabled = false) methods, as skipped.
    assert inventory.pop("sample.CalculatorTest#divides") == ("skip", 1)
    assert inventory == inventory_of(FIXTURES / "gradle-testng")


def test_jest_junit():
    assert inventory_of(FIXTURES / "jest-junit") == {
        # jest-junit writes the same "<describe titles> <test title>" into classname and name.
        "calculator adds two numbers": ("pass", 1),
        # test.each cases carry their values in the title and have no index: one id each.
        "calculator adds 1 + 2": ("pass", 1),
        "calculator adds 0 + 0": ("pass", 1),
        "calculator adds -1 + 1": ("pass", 1),
        "calculator nested group works inside a nested describe": ("pass", 1),
        "calculator divides": ("skip", 1),
        # test.todo: jest-junit writes it with no <skipped>, so it reads as a passing test.
        "calculator multiplies": ("pass", 1),
        "calculator fails": ("fail", 1),
        # jest.retryTimes: one <testcase> for all attempts.
        "calculator with retries passes on the second attempt": ("pass", 1),
        "strings trims [brackets] and spaces": ("pass", 1),
        # No describe: the attributes start with a space.
        "top-level test without describe": ("pass", 1),
    }


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_gradle_test_retry_attempts_that_failed_do_not_count(tmp_path):
    report = write(tmp_path, "TEST-a.xml", """<testsuite name="a.B">
      <testcase name="flaky()" classname="a.B"><failure message="boom"/></testcase>
      <testcase name="other()" classname="a.B"/>
      <testcase name="flaky()" classname="a.B"/>
    </testsuite>""")
    assert inventory_of(report) == {"a.B#flaky": ("pass", 1), "a.B#other": ("pass", 1)}


def test_a_test_that_failed_every_retry_is_one_failed_run(tmp_path):
    report = write(tmp_path, "TEST-a.xml", """<testsuite name="a.B">
      <testcase name="broken()" classname="a.B"><failure/></testcase>
      <testcase name="broken()" classname="a.B"><failure/></testcase>
    </testsuite>""")
    assert inventory_of(report) == {"a.B#broken": ("fail", 1)}


def test_the_same_name_in_two_report_files_counts_twice(tmp_path):
    text = '<testsuite name="a.B"><testcase name="t" classname="a.B"/></testsuite>'
    write(tmp_path, "TEST-a.B-1.xml", text)
    write(tmp_path, "TEST-a.B-2.xml", text)
    assert inventory_of(tmp_path) == {"a.B#t": ("pass", 2)}


def test_partly_skipped_invocations_count_only_the_runs_that_executed(tmp_path):
    report = write(tmp_path, "TEST-a.xml", """<testsuite name="a.B">
      <testcase name="m(int)[1]" classname="a.B"/>
      <testcase name="m(int)[2]" classname="a.B"><skipped/></testcase>
      <testcase name="m(int)[3]" classname="a.B"/>
    </testsuite>""")
    assert inventory_of(report) == {"a.B#m(int)": ("pass", 2)}


def test_classname_falls_back_to_the_suite_name(tmp_path):
    report = write(tmp_path, "r.xml", '<testsuites><testsuite name="suite"><testcase name="t"/></testsuite></testsuites>')
    assert inventory_of(report) == {"suite#t": ("pass", 1)}


def test_nested_suites_are_read_once(tmp_path):
    report = write(tmp_path, "r.xml", """<testsuites>
      <testsuite name="outer">
        <testcase name="a" classname="X"/>
        <testsuite name="inner"><testcase name="b" classname="X"/></testsuite>
      </testsuite>
    </testsuites>""")
    assert inventory_of(report) == {"X#a": ("pass", 1), "X#b": ("pass", 1)}


def test_other_xml_files_in_a_directory_are_ignored(tmp_path):
    write(tmp_path, "TEST-a.xml", '<testsuite name="a"><testcase name="t" classname="a"/></testsuite>')
    other = write(tmp_path, "testng-results.xml", "<testng-results/>")
    executions, ignored = read_reports(expand_paths([str(tmp_path)]))
    assert [e.test_id for e in executions] == ["a#t"]
    assert ignored == [other]


def test_entity_declarations_are_refused(tmp_path):
    report = write(tmp_path, "bomb.xml", '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><testsuite/>')
    with pytest.raises(ReportError, match="entities"):
        parse_report(report)


def test_malformed_xml_is_an_error(tmp_path):
    report = write(tmp_path, "broken.xml", "<testsuite><testcase")
    with pytest.raises(ReportError, match="not well-formed"):
        parse_report(report)


def test_paths_can_be_globs_and_one_argument_can_hold_several_lines(tmp_path):
    write(tmp_path, "one.xml", '<testsuite><testcase name="a" classname="X"/></testsuite>')
    (tmp_path / "sub").mkdir()
    write(tmp_path / "sub", "two.xml", '<testsuite><testcase name="b" classname="X"/></testsuite>')
    files = expand_paths([f"{tmp_path / 'one.xml'}\n\n{tmp_path / '**' / 'two.xml'}\n"])
    assert [f.name for f in files] == ["one.xml", "two.xml"]


def test_a_path_that_does_not_exist_is_an_error(tmp_path):
    with pytest.raises(ReportError, match="does not exist"):
        expand_paths([str(tmp_path / "nope.xml")])
    with pytest.raises(ReportError, match="No report files match"):
        expand_paths([str(tmp_path / "*.xml")])


def test_summarize_folds_fork_multiples():
    from headcount.reports import Execution

    runs = [Execution("a", "pass", "f")] * 4 + [Execution("b", "pass", "f")] * 2 + [Execution("c", "skip", "f")] * 2
    assert summarize(runs, fold_forks=True) == {"a": Entry("pass", 2), "b": Entry("pass", 1), "c": Entry("skip", 1)}
    assert summarize(runs) == {"a": Entry("pass", 4), "b": Entry("pass", 2), "c": Entry("skip", 2)}


def test_fold_forks_folds_each_report_directory_on_its_own():
    from headcount.reports import Execution

    # A module whose test task ran the suite in 5 forks, next to one without forks.
    # One divisor for both would be 1 and fold nothing.
    runs = (
        [Execution("core#a", "pass", "core/TEST-a.xml")] * 5
        + [Execution("core#b", "pass", "core/TEST-b.xml")] * 10
        + [Execution("cli#c", "pass", "cli/TEST-c.xml")]
        + [Execution("cli#d", "pass", "cli/TEST-d.xml")] * 3
    )
    assert summarize(runs, fold_forks=True) == {
        "core#a": Entry("pass", 1),
        "core#b": Entry("pass", 2),
        "cli#c": Entry("pass", 1),
        "cli#d": Entry("pass", 3),
    }


def test_fold_forks_still_folds_matrix_legs_in_separate_directories():
    from headcount.reports import Execution

    def leg(directory):
        return [Execution("a", "pass", f"{directory}/r.xml")] * 2 + [Execution("b", "pass", f"{directory}/r.xml")]

    runs = leg("linux") + leg("macos") + leg("windows")
    assert summarize(runs, fold_forks=True) == {"a": Entry("pass", 2), "b": Entry("pass", 1)}


def test_fold_forks_combines_a_test_seen_in_several_directories():
    from headcount.reports import Execution

    runs = (
        [Execution("t#fails", "fail", "x/r.xml"), Execution("t#fails", "pass", "y/r.xml")]
        + [Execution("t#skipped", "skip", "x/r.xml"), Execution("t#skipped", "pass", "y/r.xml")]
        + [Execution("t#never", "skip", "x/r.xml"), Execution("t#never", "skip", "y/r.xml")]
    )
    assert summarize(runs, fold_forks=True) == {
        "t#fails": Entry("fail", 2),
        "t#skipped": Entry("pass", 1),
        "t#never": Entry("skip", 2),
    }
