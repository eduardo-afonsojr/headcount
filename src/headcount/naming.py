"""Turn a JUnit XML <testcase> into a stable test id.

The id names a test *method*, not one invocation of it. Every producer marks the
invocations of a parametrized, repeated or data-driven test differently, and the
parameter part of the name is often unstable (object reprs, random values, display
names). So the invocation part is folded away here, and the number of invocations
is kept as the test's run count instead. Losing a parameter row still shows up, as
a lower run count.

How each producer names invocations (taken from the fixtures in tests/fixtures):

    Maven Surefire, JUnit 5    addCases(int, int, int)[1]    repeated()[2]    adds
    Gradle, JUnit 5            [1] 1, 2, 3    repetition 2 of 3    adds()
    Gradle, TestNG             addCases[0](1, 2, 3)          repeated  (once per invocation)
    TestNG JUnitReportReporter addCases  (once per invocation)
    pytest                     test_add_cases[1-2-3]         TestNested.test_param_in_class[1]
    jest-junit                 classname == name == "describe title test title"

Gradle drops the method name of a parametrized JUnit 5 invocation and writes only
its display name ("[1] x"). Two parametrized methods of one class can then produce
the same name, so those invocations are counted together under "<class>#[N]".
"""

from __future__ import annotations

import re

# Gradle, JUnit 5: "[1]", "[1] some display name". The method name is not in the report.
_GRADLE_INVOCATION = re.compile(r"^\[\d+\](?:\s.*)?$")
GRADLE_INVOCATIONS_KEY = "[N]"

# Gradle, JUnit 5 @RepeatedTest with its default display name.
_GRADLE_REPETITION = re.compile(r"^repetition \d+ of \d+$")
GRADLE_REPETITIONS_KEY = "repetition N of M"

# Gradle, TestNG data provider: "addCases[0](1, 2, 3)".
_TESTNG_DATA_PROVIDER = re.compile(r"^(?P<method>.+?)\[\d+\]\(.*\)$")

# Surefire, JUnit Platform: "addCases(int, int, int)[1]", "factory()[1][2]".
# Also JUnit 4 Parameterized with the default name: "test[0]".
_INDEX_SUFFIX = re.compile(r"^(?P<method>.+?)(?:\[\d+\])+$")

# pytest parametrize: "test_add[1-2-3]", "test_ids[y[1]]". The base is a Python identifier.
_PYTEST_PARAMS = re.compile(r"^(?P<method>[A-Za-z_]\w*)\[.*\]$")

_EMPTY_PARENS = "()"


def collapse_whitespace(text: str) -> str:
    """Join all runs of whitespace, newlines and tabs included, into one space."""
    return " ".join(text.split())


def method_key(name: str) -> str:
    """The method part of a test id, with any invocation marker folded away."""
    name = collapse_whitespace(name)
    if _GRADLE_INVOCATION.match(name):
        return GRADLE_INVOCATIONS_KEY
    if _GRADLE_REPETITION.match(name):
        return GRADLE_REPETITIONS_KEY
    for pattern in (_TESTNG_DATA_PROVIDER, _INDEX_SUFFIX, _PYTEST_PARAMS):
        match = pattern.match(name)
        if match:
            name = match.group("method")
            break
    # Gradle writes "adds()" where Surefire writes "adds": make both "adds".
    if name.endswith(_EMPTY_PARENS) and len(name) > len(_EMPTY_PARENS):
        name = name[: -len(_EMPTY_PARENS)]
    return name


def make_id(classname: str, name: str) -> str:
    """The id of a test: "<classname>#<method>", or the bare name when that is all there is."""
    classname = collapse_whitespace(classname)
    collapsed_name = collapse_whitespace(name)
    # jest-junit writes the same text into both attributes by default.
    if not classname or classname == collapsed_name:
        return collapsed_name
    return f"{classname}#{method_key(name)}"

