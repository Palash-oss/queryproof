import csv
import io
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import duckdb
import pytest

from queryproof import datasets, engine
from queryproof.csv_files import BadFile, read_csv, save_table
from queryproof.models import Cell, Column


@dataclass
class Loaded:
    table: str
    columns: list[Column]
    rows: list[tuple[Cell, ...]]
    notes: list[str]


type Load = Callable[..., Loaded]


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("csv")


@pytest.fixture
def load(folder: Path) -> Iterator[Load]:
    """Reads one file into a database in memory, which is quicker than making a dataset."""
    with duckdb.connect() as db:

        def load_file(data: str | bytes, name: str = "file.csv") -> Loaded:
            table = read_csv(name, data.encode() if isinstance(data, str) else data, set())
            save_table(db, table, folder)
            shown = engine.run(db, f'SELECT * FROM "{table.name}" ORDER BY rowid')
            return Loaded(
                table.name, shown.columns, [tuple(row) for row in shown.rows], table.notes
            )

        yield load_file


def one_column(load: Load, *values: str) -> tuple[str, list[Cell], str]:
    """How one column was read: its type, its values and the notes about it."""
    text = io.StringIO()
    csv.writer(text).writerows([["v", "row"]] + [[value, "x"] for value in values])
    loaded = load(text.getvalue())
    return loaded.columns[0].type, [row[0] for row in loaded.rows], " ".join(loaded.notes)


# --- Text and rows --------------------------------------------------------------------


def test_quoted_commas_lines_and_quotes(load: Load) -> None:
    rows = load('name,note\n"Shah, Ravi","two\nlines"\nAsha,"said ""hi"""\n').rows

    assert rows == [("Shah, Ravi", "two\nlines"), ("Asha", 'said "hi"')]


def test_blank_cells_and_blank_rows(load: Load) -> None:
    assert load("a,b\n1,\n\n,,\n  ,x\n").rows == [(1, None), (None, "x")]


@pytest.mark.parametrize("separator", [",", ";", "\t", "|"])
@pytest.mark.parametrize("line_end", ["\n", "\r\n", "\r"])
def test_separators_and_line_ends(load: Load, separator: str, line_end: str) -> None:
    lines = [["city", "total"], ["Pune", "5"], ["Delhi", "6"]]

    assert load(line_end.join(separator.join(line) for line in lines)).rows == [
        ("Pune", 5),
        ("Delhi", 6),
    ]


def test_a_separator_named_on_the_first_line(load: Load) -> None:
    assert load("sep=;\r\na;b\r\n1;2\r\n").rows == [(1, 2)]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be"])
def test_encodings(load: Load, encoding: str) -> None:
    loaded = load("शहर,नाम\nपुणे,Zoë\nदिल्ली,José".encode(encoding))

    assert [c.name for c in loaded.columns] == ["शहर", "नाम"]
    assert loaded.rows == [("पुणे", "Zoë"), ("दिल्ली", "José")]
    assert loaded.notes == []


def test_windows_text_is_read_with_a_note(load: Load) -> None:
    loaded = load("name\nZoë\nJosé".encode("cp1252"))

    assert loaded.rows == [("Zoë",), ("José",)]
    assert "UTF-8" in loaded.notes[0]


def test_text_is_kept_exactly(load: Load) -> None:
    odd = "'; DROP TABLE file; --"

    assert load(f"a,b\n NULL ,{odd}\n<b>x</b>,\\N").rows == [(" NULL ", odd), ("<b>x</b>", "\\N")]


def test_cells_pasted_from_a_spreadsheet(load: Load) -> None:
    pasted = 'item\tprice\n"5"" pipe"\t₹1,200\n"6" pipe\t₹1,300\n'

    assert load(pasted, "pasted.txt").rows[-1] == ('"6" pipe', 1300)


# --- Names ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("Order ID,Customer Name!,  City ", ["order_id", "customer_name", "city"]),
        ("OrderID,customerName", ["order_id", "customer_name"]),
        ("Amount (₹),2024", ["amount", "c_2024"]),
        ("order,select,rowid,time", ["c_order", "c_select", "c_rowid", "time"]),
        ("Amount,amount,AMOUNT", ["amount", "amount_2", "amount_3"]),
        ("a,,b", ["a", "column_2", "b"]),
        ('"x"" ; DROP TABLE t",a', ["x_drop_table_t", "a"]),
        ("Straße,都市", ["straße", "都市"]),
    ],
)
def test_column_names(load: Load, header: str, expected: list[str]) -> None:
    ones = ",".join("1" * (header.count(",") + 1))

    assert [column.name for column in load(f"{header}\n{ones}").columns] == expected


def test_renamed_columns_are_noted(load: Load) -> None:
    loaded = load("Amount,Amount,\n1,2,3")

    assert "More than one column is called “Amount”. One is now amount_2." in loaded.notes[0]
    assert "Column 3 had no name, so it's called column_3." in loaded.notes[1]


def test_empty_columns_at_the_end_are_left_out(load: Load) -> None:
    loaded = load("a,b,,\n1,2,,\n3,4\n")

    assert [c.name for c in loaded.columns] == ["a", "b"]
    assert loaded.notes == []


@pytest.mark.parametrize(
    ("filename", "table"),
    [
        ("Sales 2026 (final).csv", "sales_2026_final"),
        ("C:\\Users\\me\\orders.csv", "orders"),
        ("order.csv", "t_order"),
        ("...csv", "my_table"),
        ("my_table", "my_table"),
    ],
)
def test_table_names(load: Load, filename: str, table: str) -> None:
    loaded = load("a\n1", filename)

    assert loaded.table == table


# --- Numbers --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (["5", "-6", "", "0"], [5, -6, None, 0]),
        (["1.50", ".5", "2"], [1.5, 0.5, 2]),
        (["1,234", "12,34,567.50", "1,234,567"], [1234, 1234567.5, 1234567]),
        (["₹1,200", "₹ 50", "-₹5", "₹-6"], [1200, 50, -5, -6]),
        (["$5.25", "($1,000.00)"], [5.25, -1000]),
        (["Rs. 500", "Rs 20", "500/-"], [500, 20, 500]),
        (["10 €", "5-"], [10, -5]),
        (["(500)", "20"], [-500, 20]),
        (["1.5E+03", "2"], [1500, 2]),
        (["1.234,50", "0,99", "12", "1.234"], [1234.5, 0.99, 12, 1234]),
    ],
)
def test_numbers(load: Load, written: list[str], expected: list[float | None]) -> None:
    kind, values, _ = one_column(load, *written)

    assert (kind, values) == ("number", expected)


def test_percentages_are_noted(load: Load) -> None:
    kind, values, note = one_column(load, "12%", "5.5 %")

    assert (kind, values) == ("number", [12, 5.5])
    assert "12% is 12" in note


@pytest.mark.parametrize(
    ("written", "why"),
    [
        (["007", "012", "13"], "start with 0"),
        (["1234567890123456789", "2"], "too long"),
        (["₹5", "$6"], "mixes currencies"),
        (["5%", "6"], "% sign"),
        (["5", "n/a"], ""),
        (["+919812345678", "+919812345679"], ""),
        (["1.2.3", "1.2.4"], ""),
        (["1,23", "4.5"], ""),
        (["nan", "inf"], ""),
        (["(5", "6"], ""),
    ],
)
def test_numbers_that_stay_text(load: Load, written: list[str], why: str) -> None:
    kind, values, note = one_column(load, *written)

    assert (kind, values) == ("text", written)
    assert why in note
    assert bool(note) == bool(why)


def test_true_and_false(load: Load) -> None:
    assert one_column(load, "TRUE", "false", "")[:2] == ("yes_no", [True, False, None])


def test_yes_and_no_stay_as_they_are_written(load: Load) -> None:
    assert one_column(load, "yes", "no")[:2] == ("text", ["yes", "no"])


# --- Dates ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "expected", "said"),
    [
        (["2026-01-31", "2026-2-1", ""], ["2026-01-31", "2026-02-01", None], ""),
        (["05/01/2026", "31/01/2026"], ["2026-01-05", "2026-01-31"], "read as day/month/year"),
        (["01/05/2026", "01/31/2026"], ["2026-01-05", "2026-01-31"], "read as month/day/year"),
        (["05/01/2026", "06/02/2026"], ["2026-01-05", "2026-02-06"], "could be day/month or"),
        (["31-01-26", "01-02-99"], ["2026-01-31", "1999-02-01"], "read as day/month/year"),
        (["5 Jan 2026", "06-Feb-26"], ["2026-01-05", "2026-02-06"], ""),
        (["January 5, 2026", "Sept 1st 2026"], ["2026-01-05", "2026-09-01"], ""),
        (["2026-01-31T10:30:00Z"], ["2026-01-31T10:30:00"], ""),
        (["31/01/2026 1:05 PM", "31/01/2026"], ["2026-01-31T13:05:00", "2026-01-31T00:00:00"], ""),
        (["2026-01-31 00:00:00"], ["2026-01-31"], ""),
    ],
)
def test_dates(load: Load, written: list[str], expected: list[str], said: str) -> None:
    kind, values, note = one_column(load, *written)

    assert (kind, values) == ("date", expected)
    assert said in note


@pytest.mark.parametrize(
    ("written", "why"),
    [
        (["31/01/2026", "01/31/2026"], "some dates are day/month and others are month/day"),
        (["2026-01-05", "05/01/2026"], "more than one way"),
        (
            ["2026-01-05", "2026-01-06", "2026-02-30"],
            "dates don't exist. The first is in row 4",
        ),
        (["2026-01-05", "2026-01-06", "soon"], "some values aren't dates. The first is in row 4"),
        (["2026-01-05T10:00Z", "2026-01-05T10:00+05:30"], "more than one time zone"),
        (["99/99/2026"], ""),
    ],
)
def test_dates_that_stay_text(load: Load, written: list[str], why: str) -> None:
    kind, values, note = one_column(load, *written)

    assert (kind, values) == ("text", written)
    assert why in note


# --- Files that can't be used ---------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("a.csv", b"", "is empty"),
        ("a.csv", b" \n\n ", "is empty"),
        ("a.csv", b"\xef\xbb\xbf", "is empty"),
        ("a.csv", b",,\n1,2,3", "no rows under it"),
        ("a.csv", b"a,b\n", "no rows under it"),
        ("a.csv", b"PK\x03\x04rest", "spreadsheet file"),
        ("a.xlsx", b"a\n1", "spreadsheet file"),
        ("a.png", b"\x89PNG", "isn't a CSV"),
        ("a.csv", bytes(range(256)) * 4, "isn't a text file"),
        ("a.csv", b"a,b\n1,2\n\n1,2,3\n", "row 4 has 3 values, but the header has 2 columns"),
        ("a.csv", b"a,b\n1,2\n1\n", "row 3 has 1 value, but"),
        ("a.csv", b'a,b\n1,2\n"x,2\n3,4\n', "row 3 has a double quote"),
        ("a.csv", ",".join(f"c{n}" for n in range(101)).encode() + b"\n", "101 columns"),
        ("a.csv", b"a\n" + b"1\n" * (10 * 1024 * 1024 + 1), "over 20 MB"),
    ],
)
def test_bad_files_say_what_and_how_to_fix_it(
    load: Load, name: str, data: bytes, message: str
) -> None:
    if message == "101 columns":
        data += b",".join([b"1"] * 101)
    with pytest.raises(BadFile) as raised:
        load(data, name)

    assert message in raised.value.message
    assert name in raised.value.message
    assert raised.value.fix


def test_a_hundred_thousand_rows_load_quickly() -> None:
    lines = ["Order ID,Customer,City,Amount,Order Date"]
    lines += [
        f'{n},"Name {n}, Mr",City {n % 50},"₹{n % 900:,}.{n % 100:02}",{n % 28 + 1:02}/03/2026'
        for n in range(100_000)
    ]
    started = time.perf_counter()
    made = datasets.create("made", [("big.csv", "\n".join(lines).encode())]).dataset

    assert datasets.describe(made)[0].row_count == 100_000
    assert time.perf_counter() - started < 10
