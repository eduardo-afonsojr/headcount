# headcount

**Fail CI when tests silently stop running.**

A test suite can lose tests without failing. A class stops being collected, a data file
loses rows, a `skip` added for one hotfix stays forever, a refactor drops a class from
`testng.xml`. The build stays green because nothing that still runs is failing, and
nobody looks at the test count.

headcount keeps a committed inventory of which tests ran and how many times, and fails
the build when a test from that inventory goes missing, runs fewer times, or starts being
skipped. It reads JUnit XML, so it works with pytest, JUnit 5 (Maven and Gradle), TestNG,
Jest and anything else that writes that format.

![Maven reports 24,383 runs, no failures and BUILD SUCCESS; headcount's job summary lists four tests that stopped running as recorded: two that did not run, one skipped on every run, and one that ran 4 times instead of 5.](docs/datafaker-summary.png)

<sub>A copy of [Datafaker](https://github.com/datafaker-net/datafaker)'s suite with a test class renamed so Surefire no longer picks it up, one test marked `@Disabled` and one parameter row removed. Both outputs are from the same run.</sub>

## The problem, concretely

Here is a small pytest suite with an inventory recorded from a full run:

```python
class TestCheckout:
    def test_applies_discount(self): ...
    def test_rejects_expired_card(self): ...

    @pytest.mark.parametrize("currency", ["USD", "EUR", "BRL"])
    def test_formats_total(self, currency): ...


def test_empty_cart_total_is_zero(): ...
```

```text
$ pytest --junitxml=reports/junit.xml
6 passed in 0.01s
$ headcount update reports/junit.xml
headcount: wrote test-inventory.txt (4 tests).
```

Later, someone gives the class a constructor:

```python
class TestCheckout:
    def __init__(self):
        self.gateway = "sandbox"
```

pytest can no longer collect the class. It prints a warning and exits with status 0:

```text
$ pytest --junitxml=reports/junit.xml
PytestCollectionWarning: cannot collect test class 'TestCheckout' because it has a __init__ constructor
1 passed, 1 warning in 0.01s
```

Five of the six test runs are gone, and the build is green. headcount fails it:

```text
$ headcount check reports/junit.xml
headcount: FAILED. 3 of 4 recorded tests did not run as recorded.

Did not run (3):
  tests.test_checkout.TestCheckout#test_applies_discount  not in the reports (recorded: pass x1)
  tests.test_checkout.TestCheckout#test_formats_total  not in the reports (recorded: pass x3)
  tests.test_checkout.TestCheckout#test_rejects_expired_card  not in the reports (recorded: pass x1)

If these changes are intended, run `headcount update reports/junit.xml` and commit the inventory.
```

The same happens with a JUnit 5 `@CsvFileSource` that loses rows (the test *runs fewer
times*), a TestNG class that falls out of the suite file, or a test that gets a
`@Disabled` or `pytest.mark.skip` and is never re-enabled (the test is *skipped on every
run*).

## Quick start

headcount needs Python 3.10 or newer and has no dependencies.

```bash
pipx install git+https://github.com/eduardo-afonsojr/headcount
```

1. Make your test run write JUnit XML (see [Report producers](#report-producers)).
2. Record the inventory from a full, green run and commit it:

   ```bash
   headcount update reports/
   git add test-inventory.txt
   ```

3. Check every CI run against it:

   ```bash
   headcount check reports/
   ```

When tests are removed or reduced on purpose, run `headcount update` again and commit the
diff. The diff is the point: a reviewer sees exactly which tests stopped running.

## GitHub Action

The repository is also a composite action. It runs the same CLI with the runner's Python,
installs nothing, writes a Markdown report to the job summary and adds an error
annotation per lost test.

```yaml
- run: pytest --junitxml=reports/junit.xml

- name: No test stopped running
  if: ${{ !cancelled() }}       # also report when tests failed
  uses: eduardo-afonsojr/headcount@v0
  with:
    reports: reports/junit.xml
```

| Input | Default | |
| --- | --- | --- |
| `reports` | (required) | Report files, directories or globs, one per line. |
| `inventory` | `test-inventory.txt` | The committed inventory. |
| `allowlist` | | Optional [allowlist](#allowlist) file. |
| `command` | `check` | `check`, or `update` to rewrite the inventory (upload it as an artifact in a later step). |
| `summary` | `true` | Write the Markdown report to the job summary. |

Outputs: `losses` (number of recorded tests that did not run as recorded), `new-tests`, and
`stale` (`true` when `update` would change the inventory).

Complete workflows: [pytest](examples/workflows/pytest.yml) (with a manual job that rebuilds
the inventory on the CI runner) and [Gradle](examples/workflows/gradle.yml).

## What fails the check

| Compared with the inventory, a test... | Result |
| --- | --- |
| is missing from the reports | **fails** |
| ran before and is now skipped on every run | **fails** |
| ran fewer times (fewer parameter rows, repetitions, invocations) | **fails** |
| ran more times | passes, listed |
| is new | passes, listed |
| was skipped and runs again | passes, listed |
| fails | passes: your test runner already reports failures |

Only losses fail. New tests arrive from the main branch as often as from the change under
review, and failing on them would turn every pull request red whenever main gains a test.
Higher counts must pass too: the same suite can produce more parametrized rows on one OS
than another (for example on a case-insensitive file system).

`check` exits with 0 when nothing was lost, 1 on a loss, and 2 when it cannot do its job
(no reports, no test cases in them, a missing or damaged inventory). If the program reading
its output stops early, as in `headcount check ... | head`, it exits quietly with 141, as
other command-line tools do.

## The inventory

```text
# headcount inventory: one line per test, as <test id><TAB><status> <runs>.
# Regenerate it with `headcount update`; edits by hand are checked like any other line.
sample.CalculatorTest#addCases(int, int, int)	pass 3
sample.CalculatorTest#adds	pass 1
sample.CalculatorTest#divides	skip 1
```

- The status is `pass`, `fail` (some run failed) or `skip` (every run was skipped).
- The count is the number of runs that executed. Skipped runs of a test that also ran do
  not count, so a parametrized test that loses rows to a skip still shows a lower count.
  For a test whose every run was skipped, the count is the number of skipped runs.
- Lines are sorted, so the file diffs cleanly. A line that does not parse, or a test listed
  twice, is an error: a damaged line must not quietly stop guarding its test.
  `headcount update` rebuilds a damaged file.

`headcount snapshot reports/` prints an inventory without touching any file.

## Allowlist

Some counts legitimately vary: data-driven tests that read a downloaded data set, tests
that run only on one OS. List them in a file and pass it with `--allowlist` (or the
action's `allowlist` input):

```text
# Rows come from the fixtures downloaded at build time.
com.example.CatalogTest#*

# Only runs on macOS runners.
optional: com.example.KeychainTest#*
```

- A plain pattern lets the test run fewer times, but it must still run.
- `optional:` also lets it be skipped or missing.
- `*` matches any text and `?` one character. Everything else is literal, including `[`.
- Put comments on their own line and say why each entry exists. Entries that match no test
  are reported, so the list does not rot.
- Tests the allowlist lets through are listed, and the headline counts them apart
  (`67 of 72 recorded tests ran as recorded; the allowlist covers the other 5`). They do not
  prompt an `update`: recording a skip from one runner would stop the check from catching
  that test being skipped on the others.

## Report producers

| Producer | How to get JUnit XML | Where |
| --- | --- | --- |
| pytest | `pytest --junitxml=reports/junit.xml` | the file you name |
| Maven Surefire (JUnit 5, TestNG) | on by default | `target/surefire-reports/` |
| Gradle (JUnit 5, TestNG) | on by default | `build/test-results/<task>/` |
| TestNG without a build tool | default listeners on | `test-output/junitreports/` |
| Jest | `jest --reporters=default --reporters=jest-junit` | `junit.xml` |

In a multi-module build, pass every module's results directory, or a glob such as
`**/build/test-results/test/`. Point headcount at one copy of each run: Gradle with TestNG
and `useDefaultListeners` writes the same run twice (`build/test-results/` and
`build/reports/tests/.../junitreports/`). Reading both doubles every count; that stays
consistent, but it is noise.

### Checked on real suites

Besides the sample suites in `tests/fixture-projects`, headcount was run on the full test
suites of [datafaker](https://github.com/datafaker-net/datafaker) (Maven Surefire,
1,644 tests, 24,386 runs) and [TestNG](https://github.com/testng-team/testng) (Gradle,
seven modules, 2,213 tests, 19,317 runs with its core module running in 5 forks), as of
December 2026. The run counts match the build tools' own totals, and a second, unchanged
run of each passes the check. In a datafaker copy with a test class renamed so Surefire no
longer picks it up, one test marked `@Disabled` and one parameter row removed, Maven still
reported `BUILD SUCCESS`; headcount failed with exactly those four tests. TestNG's suite
run in 2 forks instead of 5 passes against an inventory recorded with 5 when
`--fold-forks` is on, and fails for 2,018 tests when it is off.

### How test ids are built

An id is `<classname>#<method>`. The invocation part of a parametrized, repeated or
data-driven test is folded away, and the number of invocations becomes the count. That
keeps ids stable when parameter values print differently from run to run, and a lost row
still shows up as a lower count.

| Producer | In the report | Test id |
| --- | --- | --- |
| Surefire, JUnit 5 | `addCases(int, int, int)[2]` | `Class#addCases(int, int, int)` |
| Surefire, JUnit 5 | `adds` | `Class#adds` |
| Gradle, JUnit 5 | `adds()` | `Class#adds` |
| Gradle, JUnit 5 | `[2] 0, 0, 0` | `Class#[N]` |
| Gradle, JUnit 5 | `repetition 2 of 3` | `Class#repetition N of M` |
| Gradle, TestNG | `addCases[1](0, 0, 0)` | `Class#addCases` |
| TestNG reporter | `addCases`, once per row | `Class#addCases` |
| pytest | `test_add_cases[0-0-0]` | `module.Class#test_add_cases` |
| jest-junit | `classname` and `name` both `calculator adds 1 + 2` | `calculator adds 1 + 2` |

Gradle writes only the display name of a JUnit 5 parametrized invocation (`[1] x`), not
the method it belongs to, and two methods can produce the same name. headcount counts all
of a class's parametrized invocations together as `Class#[N]`. A lost row or a lost
parametrized method still lowers that count; the message just names the class instead of
the method. Gradle also uses `@DisplayName` text as the test name, so renaming a display
name looks like a removed test plus a new one.

With TestNG, Gradle can append the test instance to the name: `testInt on [FactoryTest2 42]`
for a factory class that overrides `toString()`. That text is part of the id, so a
`toString()` that changes from run to run (a timestamp, a random value) makes the test look
removed and added again on every run.

Jest titles of `test.each` cases include their values and no index, so each case is its own
test id. jest-junit writes a `test.todo` as an ordinary test case with no `<skipped>`, so it
reads as a passing test, and a test turned into a todo goes unnoticed.

### Retries and reruns

A retried test should count once, or the inventory would record a flaky day as the
normal count. Each tool reports retries differently, and headcount handles each:

| Tool | How the report shows a retry | Counted as |
| --- | --- | --- |
| Surefire `rerunFailingTestsCount` | one `<testcase>` with `<flakyFailure>` or `<rerunFailure>` | one run |
| Gradle test-retry plugin | the same test case again; earlier attempts have `<failure>` | one run |
| pytest-rerunfailures | the same test case again, earlier attempts with no outcome | one run (the last) |
| TestNG `IRetryAnalyzer` | earlier attempts as `<skipped>` | one run |
| JUnit Pioneer `@RetryingTest` | earlier attempts as `<skipped>` | one run |
| Jest `jest.retryTimes` (jest-junit) | one `<testcase>`, no trace of the attempts | one run |

One limit: in Gradle, a TestNG test with `invocationCount` whose middle invocation fails
looks exactly like a retry, so that failed invocation is not counted. The test runner
reports the failure anyway.

### Forks that each run the whole suite

If every fork or matrix leg runs the complete suite and you merge their reports, each
count is multiplied by the number of forks, and that number can change with the machine.
TestNG's own build does this: its suite file is handed to every Gradle fork, and it uses
half the processors as forks, so a test that runs once shows 5 runs on a 10-core laptop and
2 on a 4-core runner.

`--fold-forks` (on `update` or `snapshot`) folds those multiples away and records the
option in the inventory, so `check` applies it too. It divides each report directory's
counts by their greatest common divisor, because each test task writes a directory of its
own and can run its own number of forks, and then divides the combined counts by theirs,
for matrix legs whose reports sit in separate directories. Leave it off otherwise: if every
count in a directory drops by the same factor, folding hides it.

For CI that *splits* tests across shards, collect every shard's reports (for example as
artifacts) and run `headcount check` once on all of them. Checking a single shard reports
every test of the other shards as missing.

## Credits

The idea comes from TestNG's own build. After tests that were compiled but never registered
went unnoticed for years, TestNG added a Gradle task, `VerifyTestExecution`, that compares
the JUnit XML of each build with a committed `execution-inventory.txt`. It fails when a
recorded test disappears, changes outcome or runs fewer times, and lets new tests and
higher counts pass. headcount takes that idea to other test frameworks and CI systems; the
code is written from scratch. TestNG is licensed under Apache-2.0.

## Development

```bash
python -m pip install pytest
python -m pytest
```

The fixtures in `tests/fixtures/` are real reports produced by the sample suites in
`tests/fixture-projects/`. `python tests/fixture-projects/regenerate.py` runs those
suites again (it needs pytest-rerunfailures, Gradle, Maven, a JDK 17+ and npm).

The project checks itself: CI runs the suite, then the action, against
[`test-inventory.txt`](test-inventory.txt).

## License

[Apache-2.0](LICENSE)
