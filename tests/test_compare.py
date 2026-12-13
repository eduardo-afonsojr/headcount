import pytest

from headcount.allowlist import parse_allowlist, rule_for
from headcount.compare import FEWER_RUNS, MISSING, NEWLY_SKIPPED, compare
from headcount.inventory import Entry, InventoryError

PASS1 = Entry("pass", 1)


def kinds(result):
    return [(loss.kind, loss.test_id) for loss in result.losses]


def test_identical_runs_pass():
    recorded = {"a#x": Entry("pass", 3), "a#y": Entry("skip", 1)}
    result = compare(recorded, dict(recorded))
    assert result.passed and not result.stale


def test_a_missing_test_fails():
    result = compare({"a#x": PASS1, "a#y": PASS1}, {"a#x": PASS1})
    assert kinds(result) == [(MISSING, "a#y")]


def test_a_missing_test_fails_even_if_it_was_skipped():
    result = compare({"a#x": Entry("skip", 1)}, {})
    assert kinds(result) == [(MISSING, "a#x")]


def test_fewer_runs_fail():
    result = compare({"a#x": Entry("pass", 3)}, {"a#x": Entry("pass", 2)})
    assert kinds(result) == [(FEWER_RUNS, "a#x")]
    assert result.losses[0].describe() == "ran 2 times, recorded 3 times"


def test_pass_to_skip_fails():
    result = compare({"a#x": PASS1}, {"a#x": Entry("skip", 1)})
    assert kinds(result) == [(NEWLY_SKIPPED, "a#x")]


def test_a_recorded_failure_that_is_now_skipped_also_fails():
    result = compare({"a#x": Entry("fail", 1)}, {"a#x": Entry("skip", 1)})
    assert kinds(result) == [(NEWLY_SKIPPED, "a#x")]


def test_more_runs_pass_but_are_reported():
    result = compare({"a#x": Entry("pass", 2)}, {"a#x": Entry("pass", 3)})
    assert result.passed and result.stale
    assert [c.test_id for c in result.more_runs] == ["a#x"]


def test_new_tests_pass_but_are_reported():
    result = compare({"a#x": PASS1}, {"a#x": PASS1, "a#new": PASS1})
    assert result.passed
    assert [c.test_id for c in result.new_tests] == ["a#new"]


def test_skip_to_pass_passes_and_is_reported():
    result = compare({"a#x": Entry("skip", 1)}, {"a#x": PASS1})
    assert result.passed
    assert [c.test_id for c in result.now_running] == ["a#x"]


def test_a_failing_test_is_not_a_loss():
    result = compare({"a#x": PASS1}, {"a#x": Entry("fail", 1)})
    assert result.passed and result.failing == ["a#x"]


def test_losses_are_sorted_by_kind_then_id():
    recorded = {"b#gone": PASS1, "a#gone": PASS1, "a#fewer": Entry("pass", 2), "a#skipped": PASS1}
    current = {"a#fewer": PASS1, "a#skipped": Entry("skip", 1)}
    assert kinds(compare(recorded, current)) == [
        (MISSING, "a#gone"),
        (MISSING, "b#gone"),
        (NEWLY_SKIPPED, "a#skipped"),
        (FEWER_RUNS, "a#fewer"),
    ]


ALLOWLIST = """
# Count depends on downloaded data.
data.Catalog#*

# macOS only.
optional: mac.Keychain#*
"""


def test_a_plain_allowlist_entry_allows_fewer_runs_only():
    rules = parse_allowlist(ALLOWLIST)
    recorded = {"data.Catalog#load": Entry("pass", 5), "data.Catalog#gone": PASS1, "data.Catalog#skip": PASS1}
    current = {"data.Catalog#load": Entry("pass", 2), "data.Catalog#skip": Entry("skip", 1)}
    result = compare(recorded, current, rules)
    assert kinds(result) == [(MISSING, "data.Catalog#gone"), (NEWLY_SKIPPED, "data.Catalog#skip")]
    assert [(loss.test_id, rule.line) for loss, rule in result.allowed] == [("data.Catalog#load", 3)]


def test_an_optional_entry_allows_missing_and_skipped():
    rules = parse_allowlist(ALLOWLIST)
    recorded = {"mac.Keychain#read": PASS1, "mac.Keychain#write": PASS1}
    result = compare(recorded, {"mac.Keychain#write": Entry("skip", 1)}, rules)
    assert result.passed
    assert len(result.allowed) == 2


def test_allowed_changes_make_the_inventory_stale_without_suggesting_an_update():
    rules = parse_allowlist(ALLOWLIST)
    result = compare({"mac.Keychain#read": PASS1}, {"mac.Keychain#read": Entry("skip", 1)}, rules)
    assert result.stale and not result.suggests_update
    with_new_test = compare({"mac.Keychain#read": PASS1}, {"mac.Keychain#read": Entry("skip", 1), "a#new": PASS1}, rules)
    assert with_new_test.suggests_update


def test_allowlist_entries_that_match_nothing_are_reported():
    rules = parse_allowlist(ALLOWLIST)
    result = compare({"data.Catalog#load": PASS1}, {"data.Catalog#load": PASS1}, rules)
    assert [str(rule) for rule in result.unused_rules] == ["optional: mac.Keychain#*"]


def test_brackets_in_patterns_are_literal():
    rules = parse_allowlist("sample.T#[N]\n")
    assert rule_for(rules, "sample.T#[N]") is not None
    assert rule_for(rules, "sample.T#N") is None


def test_question_mark_matches_one_character():
    rules = parse_allowlist("a.T#test_?\n")
    assert rule_for(rules, "a.T#test_1") is not None
    assert rule_for(rules, "a.T#test_10") is None


def test_optional_wins_when_both_kinds_match():
    rules = parse_allowlist("a.*\noptional: a.T#*\n")
    assert rule_for(rules, "a.T#x").optional


def test_an_empty_optional_entry_is_an_error():
    with pytest.raises(InventoryError, match="needs a pattern"):
        parse_allowlist("optional:\n")
