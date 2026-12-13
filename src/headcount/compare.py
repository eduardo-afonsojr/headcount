"""The rules: compare what ran now with what the inventory recorded.

Only a loss fails the check:

- a recorded test that is missing from the reports;
- a recorded test that ran before and now is skipped on every run;
- a recorded test that runs fewer times than recorded.

Everything else is reported but passes. A new test arrives from the main branch as
often as from the change under review, and failing on it would turn every pull
request red the moment main gains a test. A higher count is just as harmless: on a
case-insensitive file system a parametrized source can yield an extra row that Linux
does not, so the same suite can count higher on one OS than another.

Failing tests are not this tool's business: the test runner already reports them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Sequence

from .allowlist import Rule, matching_rules, rule_for
from .inventory import Entry
from .reports import FAIL

MISSING = "missing"
NEWLY_SKIPPED = "newly skipped"
FEWER_RUNS = "fewer runs"

LOSS_KINDS = (MISSING, NEWLY_SKIPPED, FEWER_RUNS)


@dataclass(frozen=True)
class Loss:
    kind: str
    test_id: str
    recorded: Entry
    current: Entry | None

    def describe(self) -> str:
        if self.kind == MISSING:
            return f"not in the reports (recorded: {self.recorded})"
        if self.kind == NEWLY_SKIPPED:
            return f"skipped on every run (recorded: {self.recorded}, now: {self.current})"
        assert self.current is not None
        return f"ran {_times(self.current.runs)}, recorded {_times(self.recorded.runs)}"


@dataclass(frozen=True)
class Change:
    test_id: str
    recorded: Entry | None
    current: Entry


@dataclass
class Result:
    losses: list[Loss] = field(default_factory=list)
    allowed: list[tuple[Loss, Rule]] = field(default_factory=list)
    new_tests: list[Change] = field(default_factory=list)
    more_runs: list[Change] = field(default_factory=list)
    now_running: list[Change] = field(default_factory=list)
    failing: list[str] = field(default_factory=list)
    unused_rules: list[Rule] = field(default_factory=list)
    recorded_count: int = 0
    current_count: int = 0

    @property
    def passed(self) -> bool:
        return not self.losses

    @property
    def stale(self) -> bool:
        """True when `headcount update` would change the inventory."""
        return bool(self.losses or self.allowed or self.new_tests or self.more_runs or self.now_running)

    @property
    def suggests_update(self) -> bool:
        """True when the inventory is out of date in a way the allowlist does not cover.

        Differences the allowlist permits are left out: recording them with `update`
        (a platform skip, a lower data-driven count) would defeat the allowlist.
        """
        return bool(self.losses or self.new_tests or self.more_runs or self.now_running)


def compare(recorded: Mapping[str, Entry], current: Mapping[str, Entry], rules: Sequence[Rule] = ()) -> Result:
    result = Result(recorded_count=len(recorded), current_count=len(current))
    used: set[int] = set()

    for test_id in sorted(recorded):
        was = recorded[test_id]
        now = current.get(test_id)
        rule = rule_for(rules, test_id)
        used.update(id(r) for r in matching_rules(rules, test_id))

        loss: Loss | None = None
        if now is None:
            loss = Loss(MISSING, test_id, was, None)
        elif was.ran and not now.ran:
            loss = Loss(NEWLY_SKIPPED, test_id, was, now)
        elif was.ran and now.runs < was.runs:
            loss = Loss(FEWER_RUNS, test_id, was, now)
        elif not was.ran and now.ran:
            result.now_running.append(Change(test_id, was, now))
        elif was.ran and now.runs > was.runs:
            result.more_runs.append(Change(test_id, was, now))

        if loss is not None:
            if rule is not None and (rule.optional or loss.kind == FEWER_RUNS):
                result.allowed.append((loss, rule))
            else:
                result.losses.append(loss)

    for test_id in sorted(current):
        if test_id not in recorded:
            result.new_tests.append(Change(test_id, None, current[test_id]))
            used.update(id(r) for r in matching_rules(rules, test_id))
        if current[test_id].status == FAIL:
            result.failing.append(test_id)

    result.losses.sort(key=lambda loss: (LOSS_KINDS.index(loss.kind), loss.test_id))
    result.unused_rules = [rule for rule in rules if id(rule) not in used]
    return result


def _times(count: int) -> str:
    return "once" if count == 1 else f"{count} times"
