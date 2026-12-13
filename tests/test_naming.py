import pytest

from headcount.naming import make_id, method_key


@pytest.mark.parametrize(
    "name, expected",
    [
        # Maven Surefire, JUnit 5
        ("adds", "adds"),
        ("addCases(int, int, int)[1]", "addCases(int, int, int)"),
        ("repeated()[3]", "repeated"),
        ("dynamicChecks()[2]", "dynamicChecks"),
        ("factory()[1][2]", "factory"),
        # Gradle, JUnit 5
        ("adds()", "adds"),
        ("[1] 1, 2, 3", "[N]"),
        ("[12]", "[N]"),
        ('[1] {\n\t"name": "Basic Resource"\n}', "[N]"),
        ("repetition 2 of 3", "repetition N of M"),
        ("subtracts two numbers", "subtracts two numbers"),
        # Gradle, TestNG
        ("addCases[0](1, 2, 3)", "addCases"),
        ("pooledInvocations[1](true)", "pooledInvocations"),
        # pytest
        ("test_add_cases[1-2-3]", "test_add_cases"),
        ("test_tricky_ids[y[1]]", "test_tricky_ids"),
        ("test_tricky_ids[a b]", "test_tricky_ids"),
        ("test_param_in_class[1]", "test_param_in_class"),
        # JUnit 4 Parameterized
        ("test[0]", "test"),
        ("test[0: foo]", "test"),
        # Left alone
        ("()", "()"),
        ("sum is [1, 2]", "sum is [1, 2]"),
    ],
)
def test_method_key_folds_invocations(name, expected):
    assert method_key(name) == expected


def test_id_joins_class_and_method():
    assert make_id("sample.CalculatorTest", "addCases(int, int, int)[2]") == "sample.CalculatorTest#addCases(int, int, int)"


def test_nested_class_keeps_its_binary_name():
    assert make_id("sample.CalculatorTest$WhenNested", "insideNested()") == "sample.CalculatorTest$WhenNested#insideNested"


def test_jest_junit_default_uses_the_name_alone():
    title = "calculator adds two numbers"
    assert make_id(title, title) == title


def test_missing_classname_uses_the_name_alone():
    assert make_id("", "test_x") == "test_x"


def test_whitespace_is_collapsed_so_ids_fit_on_one_line():
    assert make_id("  a.B ", "does\tthe\nthing") == "a.B#does the thing"
