import pytest

from headcount.inventory import Entry, InventoryError, format_inventory, parse_inventory


def test_round_trip_is_sorted_and_stable():
    entries = {"b.T#x": Entry("pass", 3), "a.T#y": Entry("skip", 1), "a.T#z": Entry("fail", 2)}
    text = format_inventory(entries)
    body = [line for line in text.splitlines() if not line.startswith("#")]
    assert body == ["a.T#y\tskip 1", "a.T#z\tfail 2", "b.T#x\tpass 3"]
    assert parse_inventory(text).entries == entries
    assert format_inventory(parse_inventory(text).entries) == text


def test_ids_with_spaces_and_brackets_survive():
    entries = {"calculator adds 1 + 2": Entry("pass", 1), "sample.T#[N]": Entry("pass", 7)}
    assert parse_inventory(format_inventory(entries)).entries == entries


def test_an_id_that_starts_with_a_hash_is_not_read_as_a_comment():
    entries = {"#123 regression": Entry("pass", 1), "\\odd": Entry("pass", 1)}
    text = format_inventory(entries)
    assert "\\#123 regression\tpass 1" in text
    assert parse_inventory(text).entries == entries


def test_options_are_recorded():
    inventory = parse_inventory(format_inventory({"a#b": Entry("pass", 1)}, ["fold-forks"]))
    assert inventory.fold_forks


def test_unknown_options_are_refused():
    with pytest.raises(InventoryError, match="unknown option"):
        parse_inventory("# options: fold-spoons\na#b\tpass 1\n")


@pytest.mark.parametrize(
    "line",
    [
        "a#b pass 1",  # spaces instead of the tab, as an editor might leave it
        "a#b\tpass",
        "a#b\tpass 0",
        "a#b\tpassed 1",
        "a#b\tpass 1 ",
        "\tpass 1",
    ],
)
def test_a_damaged_line_is_an_error_not_a_missing_test(line):
    with pytest.raises(InventoryError, match=r"inventory:2: malformed line"):
        parse_inventory(f"x#y\tpass 1\n{line}\n")


def test_a_duplicate_id_is_an_error():
    with pytest.raises(InventoryError, match="duplicate entry for 'a#b' \\(first on line 1\\)"):
        parse_inventory("a#b\tpass 3\na#b\tpass 1\n")


def test_blank_lines_and_comments_are_fine():
    assert parse_inventory("# hello\n\na#b\tpass 1\n\n").entries == {"a#b": Entry("pass", 1)}


def test_windows_line_endings_are_fine():
    assert parse_inventory("a#b\tpass 1\r\nc#d\tskip 2\r\n").entries == {"a#b": Entry("pass", 1), "c#d": Entry("skip", 2)}
