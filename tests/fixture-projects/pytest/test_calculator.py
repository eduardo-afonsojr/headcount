"""Sample suite for the pytest fixtures. Each test covers one naming or outcome case."""
import pytest


def add(a, b):
    return a + b


def test_add():
    assert add(1, 2) == 3


@pytest.mark.parametrize("a,b,expected", [(1, 2, 3), (0, 0, 0), (-1, 1, 0)])
def test_add_cases(a, b, expected):
    assert add(a, b) == expected


@pytest.mark.parametrize("value", ["x", "y[1]", "a b"])
def test_tricky_ids(value):
    assert value.strip()


@pytest.mark.skip(reason="not implemented yet")
def test_divide():
    pass


def test_runtime_skip():
    pytest.skip("needs a GPU")


@pytest.mark.xfail(reason="known bug")
def test_known_bug():
    assert add(1, 1) == 3


def test_fails():
    assert add(2, 2) == 5


_flaky_calls = {"n": 0}


@pytest.mark.flaky(reruns=2)
def test_flaky_passes_on_rerun():
    _flaky_calls["n"] += 1
    assert _flaky_calls["n"] > 1


@pytest.mark.flaky(reruns=1)
def test_flaky_never_passes():
    assert False


class TestNested:
    def test_inside_class(self):
        assert True

    @pytest.mark.parametrize("n", [1, 2])
    def test_param_in_class(self, n):
        assert n > 0
