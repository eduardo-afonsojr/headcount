"""The allowlist: tests whose run count may legitimately change.

One pattern per line. A line starting with '#' is a comment; use one to say why each
entry is there (comments go on their own line, since test ids can contain '#'):

    # Data set size depends on the fixtures downloaded at build time.
    com.example.CatalogTest#*

    # Runs only on macOS runners.
    optional: com.example.KeychainTest#*

A plain pattern lets the test run fewer times than recorded, but it must still run.
An "optional:" pattern also lets it be skipped or missing. In patterns, '*' matches
any text and '?' one character; every other character, '[' included, is literal,
because test ids are full of brackets.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Sequence

from .inventory import InventoryError

OPTIONAL_PREFIX = "optional:"


@dataclass
class Rule:
    pattern: str
    optional: bool
    line: int
    regex: re.Pattern = field(repr=False, compare=False)

    def matches(self, test_id: str) -> bool:
        return self.regex.fullmatch(test_id) is not None

    def __str__(self) -> str:
        return f"{OPTIONAL_PREFIX} {self.pattern}" if self.optional else self.pattern


def compile_pattern(pattern: str) -> re.Pattern:
    parts = []
    for char in pattern:
        if char == "*":
            parts.append(".*")
        elif char == "?":
            parts.append(".")
        else:
            parts.append(re.escape(char))
    return re.compile("".join(parts), re.DOTALL)


def parse_allowlist(text: str, name: str = "allowlist") -> list[Rule]:
    rules: list[Rule] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        optional = line.startswith(OPTIONAL_PREFIX)
        pattern = line[len(OPTIONAL_PREFIX) :].strip() if optional else line
        if not pattern:
            raise InventoryError(f"{name}:{number}: '{OPTIONAL_PREFIX}' needs a pattern after it.")
        rules.append(Rule(pattern, optional, number, compile_pattern(pattern)))
    return rules


def matching_rules(rules: Sequence[Rule], test_id: str) -> list[Rule]:
    return [rule for rule in rules if rule.matches(test_id)]


def rule_for(rules: Sequence[Rule], test_id: str) -> Rule | None:
    """The rule that applies to a test: an optional rule wins over a plain one."""
    matching = matching_rules(rules, test_id)
    if not matching:
        return None
    for rule in matching:
        if rule.optional:
            return rule
    return matching[0]
