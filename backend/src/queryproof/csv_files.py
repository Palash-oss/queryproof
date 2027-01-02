"""CSV files: works out what's in one, and says what it had to decide on the way.

Files come from strangers, so nothing here guesses quietly. A value that doesn't fit its
column's type keeps the whole column as text, and a choice between two readings is a note.
"""

import csv
import gzip
import io
import itertools
import re
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Literal

import duckdb

from queryproof.naming import clean_name, quote_name, quote_text, unused

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_COLUMNS = 100
MOST_TITLES = 5

type SqlType = Literal["VARCHAR", "BIGINT", "DOUBLE", "DATE", "TIMESTAMP", "BOOLEAN"]


class BadFile(Exception):
    """A file that can't be used: what's wrong, and how to fix it."""

    def __init__(self, message: str, fix: str) -> None:
        super().__init__(message)
        self.message = message
        self.fix = fix


@dataclass
class CsvColumn:
    name: str
    type: SqlType
    # Text the database can read as the type. None is a blank.
    values: list[str | None]
    # An ISO code, "?" for a sign that several currencies share, or None without a sign.
    currency: str | None = None


@dataclass
class CsvTable:
    name: str
    columns: list[CsvColumn]
    notes: list[str] = field(default_factory=list)


def read_csv(filename: str, data: bytes, taken_names: set[str]) -> CsvTable:
    """Read one file. The table gets a name that isn't taken yet."""
    filename = _short(re.split(r"[/\\]", filename)[-1].strip() or "Your file")
    filename, data = _unzipped(filename, data)
    _refuse_other_files(filename, data)
    text, notes = _decode(filename, data)
    header, rows, row_numbers, titles = _split(filename, text)
    if titles:
        first = "Row 1 looks" if titles == 1 else f"The first {titles} rows look"
        notes.append(f"{first} like a title, so the headings were read from the row below.")

    columns: list[CsvColumn] = []
    names: set[str] = set()
    cells_by_column = list(zip(*rows, strict=True))
    for number, title in enumerate(header, start=1):
        cells = cells_by_column[number - 1]
        title = title.strip()
        if not title and not any(cell.strip() for cell in cells):
            continue  # Spreadsheets often save an empty column after the last real one.
        cleaned = clean_name(title, prefix="c_", fallback=f"column_{number}")
        name = unused(cleaned, names)
        names.add(name)
        if not title:
            notes.append(f"Column {number} had no name, so it's called {name}.")
        elif name != cleaned:
            notes.append(f"More than one column is called “{_short(title)}”. One is now {name}.")
        column, column_notes = _read_column(name, title, cells, row_numbers)
        columns.append(column)
        notes += column_notes

    stem = PurePosixPath(filename).stem if "." in filename else filename
    table = unused(clean_name(stem, prefix="t_", fallback="my_table"), taken_names)
    return CsvTable(table, columns, [f"{filename}: {note}" for note in notes])


def save_table(db: duckdb.DuckDBPyConnection, table: CsvTable, folder: Path) -> None:
    """Save a table through a tidy file in `folder`. Adding rows one by one takes minutes."""
    tidy = folder / "tidy.csv"
    with tidy.open("w", encoding="utf-8", newline="") as file:
        rows = zip(*(column.values for column in table.columns), strict=True)
        csv.writer(file, lineterminator="\n").writerows(rows)
    types = ", ".join(f"{quote_text(c.name)}: '{c.type}'" for c in table.columns)
    name = quote_name(table.name)
    db.execute(
        f"CREATE TABLE {name} AS SELECT * FROM read_csv({quote_text(str(tidy))}, "
        f"columns = {{{types}}}, auto_detect = false, header = false, delim = ',', "
        "quote = '\"', escape = '\"', nullstr = '')"
    )
    for column in table.columns:
        if column.currency:
            db.execute(
                f"COMMENT ON COLUMN {name}.{quote_name(column.name)} "
                f"IS {quote_text(CURRENCY_COMMENT + column.currency)}"
            )
    tidy.unlink()


# Kept with the column in the database, so adding a file later still sees every currency.
CURRENCY_COMMENT = "currency:"


# --- From bytes to rows ---------------------------------------------------------------


def _unzipped(filename: str, data: bytes) -> tuple[str, bytes]:
    """The browser sends files gzipped, because hosts limit how big a request can be.

    Stops just past the size limit: a tiny file can unpack to many gigabytes.
    """
    name = re.sub(r"\.gz$", "", filename, flags=re.IGNORECASE) or filename
    if not data.startswith(b"\x1f\x8b"):
        return name, data
    try:
        with gzip.open(io.BytesIO(data)) as file:
            return name, file.read(MAX_FILE_BYTES + 1)
    except (OSError, EOFError, zlib.error) as error:
        raise BadFile(
            f"{filename} couldn't be unpacked. It may be damaged.", "Add the CSV file itself."
        ) from error


def _refuse_other_files(filename: str, data: bytes) -> None:
    kind = PurePosixPath(filename).suffix.lower()
    if data.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")) or kind in {".xlsx", ".xls", ".ods"}:
        raise BadFile(
            f"{filename} is a spreadsheet file, not a CSV.",
            "Open it in Excel or Sheets, save the sheet as CSV, then add that file.",
        )
    if kind not in {"", ".csv", ".tsv", ".txt"}:
        raise BadFile(f"{filename} isn't a CSV file.", "Add a file that ends in .csv.")
    if len(data) > MAX_FILE_BYTES:
        raise BadFile(
            f"{filename} is over 20 MB.", "Remove the columns or rows you don't need, or split it."
        )
    if not data.strip():
        raise BadFile(f"{filename} is empty.", "Add a file with a header row and some rows.")


def _decode(filename: str, data: bytes) -> tuple[str, list[str]]:
    notes: list[str] = []
    # Text in UTF-16 has a zero in one half of many letters, and never in the other half.
    zeros_first, zeros_second = data[:400:2].count(0), data[1:400:2].count(0)
    try:
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = data.decode("utf-16")
        elif zeros_second and not zeros_first:
            text = data.decode("utf-16-le")
        elif zeros_first and not zeros_second:
            text = data.decode("utf-16-be")
        else:
            text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
        notes.append(
            "It isn't saved as UTF-8, so it was read as Windows text. "
            "Check that names with accents look right."
        )
    control = sum(text.count(chr(code)) for code in range(32) if chr(code) not in "\t\n\r\f\v")
    if "\0" in text or control > len(text) / 100:
        raise BadFile(
            f"{filename} isn't a text file, so it can't be read as a CSV.",
            "Open it in the program that made it and save it as CSV.",
        )
    return text, notes


def _split(filename: str, text: str) -> tuple[list[str], list[list[str]], list[int], int]:
    """The header, the rows that aren't empty, each row's number in a spreadsheet, and how many
    title lines were skipped above the header."""
    separator = _separator(text)
    # Excel writes the separator on a line of its own in some countries.
    named = re.match(r"\ufeff?sep=(.)\r?\n", text)
    skipped = 0
    if named:
        separator, text, skipped = named[1], text[named.end() :], 1

    numbered = _rows(filename, text, separator, skipped)
    _, header = next(numbered, (0, []))
    titles = 0
    while _filled(header) == 1:
        after = next(numbered, None)
        if after is None:
            break
        if titles < MOST_TITLES and (_is_title(after[1]) or _looks_like_header(after[1])):
            header, titles = after[1], titles + 1
            continue
        numbered = itertools.chain([after], numbered)
        break
    # Files often have commas after the last real column, in some rows or in all of them.
    named_width = len(header)
    while named_width and not header[named_width - 1].strip():
        named_width -= 1
    if not named_width:
        raise BadFile(f"{filename} is empty.", "Add a file with a header row and some rows.")

    rows: list[list[str]] = []
    row_numbers: list[int] = []
    width = named_width
    for number, row in numbered:
        while len(row) > named_width and not row[-1].strip():
            row.pop()
        if not named_width <= len(row) <= len(header):
            values = "1 value" if len(row) == 1 else f"{len(row)} values"
            columns = "1 column" if named_width == 1 else f"{named_width} columns"
            mark = {"\t": "tab", ";": "semicolon", "|": "| sign"}.get(separator, "comma")
            raise BadFile(
                f"{filename}: row {number} has {values}, but the header has {columns}.",
                f"Make row {number} match the header. If a value has a {mark} in it, "
                "put double quotes around that value.",
            )
        width = max(width, len(row))
        rows.append(row)
        row_numbers.append(number)
    if width > MAX_COLUMNS:
        raise BadFile(
            f"{filename} has {width} columns. The limit is {MAX_COLUMNS}.",
            "Remove the columns you don't need.",
        )
    if not rows:
        raise BadFile(
            f"{filename} has a header row but no rows under it.", "Add at least one row of data."
        )
    if width > named_width:
        for row in rows:
            row += [""] * (width - len(row))
    return header[:width], rows, row_numbers, titles


def _filled(row: list[str]) -> int:
    return sum(1 for cell in row if cell.strip())


def _is_title(row: list[str]) -> bool:
    return len(row) > 1 and _filled(row) == 1 and bool(row[0].strip())


def _looks_like_header(row: list[str]) -> bool:
    """Two or more words, no gaps and nothing that could be a number or a date."""
    cells = [cell.strip() for cell in row]
    while cells and not cells[-1]:
        cells.pop()
    return len(cells) > 1 and all(cell and not re.search(r"^\W*\d", cell) for cell in cells)


def _rows(
    filename: str, text: str, separator: str, skipped: int
) -> Iterator[tuple[int, list[str]]]:
    """Each row that isn't empty, with its number as a spreadsheet shows it."""
    try:
        yield from _reader_rows(text, separator, csv.QUOTE_MINIMAL, skipped)
    except _BrokenQuote as broken:
        # Cells copied from Excel can hold a stray quote, as in 5" pipe, and mean nothing by it.
        if separator == "\t" and broken.row > skipped:
            yield from (
                (number, row)
                for number, row in _reader_rows(text, separator, csv.QUOTE_NONE, skipped)
                if number >= broken.row
            )
            return
        raise BadFile(
            f"{filename}: row {broken.row} has a double quote that is never closed, "
            "or one in the wrong place.",
            f'Check the double quotes in row {broken.row}. Inside a quoted value, write " as "".',
        ) from broken


class _BrokenQuote(Exception):
    def __init__(self, row: int) -> None:
        super().__init__(row)
        self.row = row


def _reader_rows(
    text: str, separator: str, quoting: Literal[0, 3], skipped: int
) -> Iterator[tuple[int, list[str]]]:
    number = skipped
    reader = csv.reader(
        io.StringIO(text, newline=""), delimiter=separator, strict=True, quoting=quoting
    )
    try:
        for row in reader:
            number += 1
            if any(row) and any(cell.strip() for cell in row):
                yield number, row
    except csv.Error as error:
        raise _BrokenQuote(number + 1) from error


def _separator(text: str) -> str:
    """The separator that splits the first rows most evenly into the most columns."""
    best, best_score = ",", (0.0, 0)
    for separator in ",;\t|":
        rows: list[list[str]] = []
        try:
            for row in csv.reader(io.StringIO(text[:65536], newline=""), delimiter=separator):
                if any(row):
                    rows.append(row)
                if len(rows) == 20:
                    break
        except csv.Error:
            pass
        if not rows or len(rows[0]) < 2:
            continue
        even = sum(len(row) == len(rows[0]) for row in rows) / len(rows)
        if (even, len(rows[0])) > best_score:
            best, best_score = separator, (even, len(rows[0]))
    return best


def _short(text: str) -> str:
    return text if len(text) <= 60 else text[:59] + "…"


# --- From text to types ---------------------------------------------------------------


def _read_column(
    name: str, title: str, cells: tuple[str, ...], row_numbers: list[int]
) -> tuple[CsvColumn, list[str]]:
    """Give a column the one type that fits all its values, or leave it as text."""
    # Each different value is read once. Most columns repeat a few values many times.
    distinct = {cell: cell.strip() for cell in set(cells)}
    filled = {text for text in distinct.values() if text}

    def column(sql_type: SqlType, read: dict[str, str], currency: str | None = None) -> CsvColumn:
        by_cell = {cell: read.get(text) for cell, text in distinct.items()}
        return CsvColumn(name, sql_type, [by_cell[cell] for cell in cells], currency)

    text_column = CsvColumn(name, "VARCHAR", [cell if distinct[cell] else None for cell in cells])
    if not filled:
        return text_column, []
    if all(text.lower() in {"true", "false"} for text in filled):
        return column("BOOLEAN", {text: text.lower() for text in filled}), []

    numbers = _read_numbers(filled)
    if numbers is not None:
        if numbers.problem:
            return text_column, [f"{name} stays text, because {numbers.problem}."]
        currency = numbers.currency or ("INR" if "₹" in title else "?" if "$" in title else None)
        whole = all(re.fullmatch(r"-?\d+", value) for value in numbers.values.values())
        notes = [f"{name}: {note}" for note in numbers.notes]
        return column("BIGINT" if whole else "DOUBLE", numbers.values, currency), notes

    dates = _read_dates(filled)
    if dates is not None:
        if dates.values is None:
            odd = (
                row
                for row, cell in zip(row_numbers, cells, strict=True)
                if distinct[cell] in dates.odd
            )
            where = f" The first is in row {next(odd)}." if dates.odd else ""
            return text_column, [f"{name} stays text, because {dates.note}.{where}"]
        notes = [f"{name} {dates.note}."] if dates.note else []
        return column("TIMESTAMP" if dates.has_times else "DATE", dates.values), notes
    return text_column, []


@dataclass
class Reread:
    """A text column read again. Text that isn't in `values` becomes blank."""

    type: SqlType
    values: dict[str, str]
    currency: str | None = None


def reread_numbers(texts: set[str]) -> Reread | None:
    """The numbers among some texts, such as all but "N/A". None when they can't be one column."""
    numbers = {text for text in texts if _read_numbers({text.strip()}) is not None}
    found = _read_numbers({text.strip() for text in numbers}) if numbers else None
    if found is None or found.problem:
        return None
    whole = all(re.fullmatch(r"-?\d+", value) for value in found.values.values())
    values = {text: found.values[text.strip()] for text in numbers}
    return Reread("BIGINT" if whole else "DOUBLE", values, found.currency)


def has_mixed_dates(texts: set[str]) -> bool:
    """True when every text is a date, but they are written in ways that don't fit together."""
    dates = _read_dates({text.strip() for text in texts})
    return dates is not None and dates.values is None and not dates.odd


def reread_dates(texts: set[str]) -> Reread | None:
    """Dates in several styles, each read on its own. None when one could mean two days."""
    values: dict[str, str] = {}
    has_times = False
    for style in _DATE_STYLES:
        written = {text for text in texts if text not in values and style(text.strip())}
        if not written:
            continue
        found = _read_dates({text.strip() for text in written})
        if found is None or found.values is None or found.is_a_guess:
            return None
        values |= {text: found.values[text.strip()] for text in written}
        has_times = has_times or found.has_times
    if len(values) < len(texts):
        return None
    return Reread("TIMESTAMP" if has_times else "DATE", values)


@dataclass
class _Numbers:
    values: dict[str, str]
    currency: str | None = None
    notes: list[str] = field(default_factory=list)
    # Why these numbers have to stay text.
    problem: str | None = None


_PLAIN_NUMBER = re.compile(r"-?(?:0|[1-9]\d{0,14})(?:\.\d+)?")
_SIGN = r"₹|\$|€|£|(?i:Rs\.?|INR|USD|EUR|GBP)"
_CURRENCIES = {"₹": "INR", "INR": "INR", "€": "EUR", "EUR": "EUR", "£": "GBP", "GBP": "GBP"}
_CURRENCIES |= {"USD": "USD", "$": "?", "RS": "?"}
_NUMBER = re.compile(
    rf"(?P<open>\()?(?P<minus>[-−])?\s*(?P<before>{_SIGN})?\s*(?P<minus2>[-−])?\s*"
    rf"(?P<digits>\d[\d.,]*(?:[eE][+-]?\d{{1,2}})?|\.\d+)"
    rf"\s*(?P<after>{_SIGN}|%)?(?:/-)?(?P<minus3>-)?(?P<close>\))?"
)
# 1,234,567.89 and the Indian 12,34,567.89
_COMMAS_GROUP = re.compile(
    r"(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d+)?(?:[eE][+-]?\d+)?|\.\d+"
)
# 1.234.567,89
_COMMA_DECIMAL = re.compile(r"(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d+)?")


def _read_numbers(texts: set[str]) -> _Numbers | None:
    """None unless every text is a number."""
    values: dict[str, str] = {}
    written: list[tuple[str, re.Match[str]]] = []
    for text in texts:
        if _PLAIN_NUMBER.fullmatch(text):
            values[text] = text
            continue
        match = _NUMBER.fullmatch(text)
        if match is None or bool(match["open"]) != bool(match["close"]):
            return None
        written.append((text, match))

    notes: list[str] = []
    if all(_COMMAS_GROUP.fullmatch(match["digits"]) for _, match in written):
        decimal_comma = False
    elif all(
        _COMMA_DECIMAL.fullmatch(digits)
        for digits in [m["digits"] for _, m in written] + [text.lstrip("-") for text in values]
    ):
        decimal_comma = True
        values = {text: text.replace(".", "") for text in values}
        notes.append("the comma was read as the decimal point")
    else:
        return None

    found = _Numbers(values, notes=notes)
    signs: set[str] = set()
    percents = 0
    for text, match in written:
        digits = match["digits"]
        digits = digits.replace(".", "").replace(",", ".") if decimal_comma else digits
        digits = digits.replace(",", "")
        whole = re.split(r"[.eE]", digits)[0]
        if re.match(r"0\d", whole) or len(whole) > 15:
            found.problem = "it holds codes that start with 0 or are too long to be a number"
            return found
        percents += match["after"] == "%"
        signs |= {
            _CURRENCIES[sign.upper().rstrip(".")]
            for sign in (match["before"], match["after"])
            if sign and sign != "%"
        }
        negative = match["open"] or match["minus"] or match["minus2"] or match["minus3"]
        found.values[text] = ("-" if negative else "") + digits

    if len(signs) > 1:
        found.problem = "it mixes currencies, which can't be added together"
    elif percents and percents < len(texts):
        found.problem = "some values have a % sign and some don't"
    elif percents:
        found.notes.append("percentages were read as numbers, so 12% is 12")
    found.currency = next(iter(signs), None)
    return found


@dataclass
class _Dates:
    # None when the column has to stay text. The note then says why.
    values: dict[str, str] | None
    note: str = ""
    has_times: bool = False
    odd: set[str] = field(default_factory=set)
    # True when day/month and month/day both fit.
    is_a_guess: bool = False


_TIME = (
    r"(?:(?:T|,?\s+)(?P<hour>\d{1,2}):(?P<minute>\d{2})(?::(?P<second>\d{2})(?:[.,]\d+)?)?"
    r"\s*(?P<half>[AaPp][Mm])?\s*(?P<zone>Z|[+-]\d{2}:?\d{2})?)?"
)
_YEAR_FIRST = re.compile(r"(?P<y>\d{4})([-/.])(?P<m>\d{1,2})\2(?P<d>\d{1,2})" + _TIME)
_YEAR_LAST = re.compile(r"(?P<a>\d{1,2})([-/.])(?P<b>\d{1,2})\2(?P<y>\d{4}|(?<!\.)\d{2})" + _TIME)
_DAY_MONTH_NAME = re.compile(
    r"(?P<d>\d{1,2})(?:st|nd|rd|th)?[\s/-]*(?P<name>[A-Za-z]{3,9})\.?,?[\s/-]*(?P<y>\d{4}|\d{2})"
    + _TIME
)
_MONTH_NAME_DAY = re.compile(
    r"(?P<name>[A-Za-z]{3,9})\.?\s*(?P<d>\d{1,2})(?:st|nd|rd|th)?,?\s+(?P<y>\d{4})" + _TIME
)
_MONTHS = [
    *("january", "february", "march", "april", "may", "june"),
    *("july", "august", "september", "october", "november", "december"),
]


def _with_month_name(text: str) -> re.Match[str] | None:
    return _DAY_MONTH_NAME.fullmatch(text) or _MONTH_NAME_DAY.fullmatch(text)


_DATE_STYLES: list[Callable[[str], re.Match[str] | None]] = [
    _YEAR_FIRST.fullmatch,
    _YEAR_LAST.fullmatch,
    _with_month_name,
]


def _read_dates(texts: set[str]) -> _Dates | None:
    """None when these aren't dates at all."""
    styles = _DATE_STYLES
    few = [text for text, _ in zip(texts, range(200), strict=False)]
    if sum(any(style(text) for style in styles) for text in few) < len(few) * 0.6:
        return None

    by_style = [{text: match for text in texts if (match := style(text))} for style in styles]
    matches = max(by_style, key=len)
    if len(matches) < len(texts):
        if sum(map(len, by_style)) == len(texts):
            return _Dates(None, "its dates are written in more than one way")
        return _Dates(None, "some values aren't dates", odd=texts - set().union(*by_style))

    note = ""
    month_first = is_a_guess = False
    if matches is by_style[1]:
        day_first_only = any(int(match["a"]) > 12 for match in matches.values())
        month_first_only = any(int(match["b"]) > 12 for match in matches.values())
        if day_first_only and month_first_only:
            return _Dates(None, "some dates are day/month and others are month/day")
        month_first = month_first_only
        if day_first_only:
            note = "was read as day/month/year"
        elif month_first_only:
            note = "was read as month/day/year"
        else:
            is_a_guess = True
            note = (
                "could be day/month or month/day. It was read as day/month/year. "
                "If that's wrong, write the dates like 2026-01-31 and add the file again"
            )

    moments: dict[str, datetime] = {}
    odd: set[str] = set()
    zones: set[str] = set()
    for text, match in matches.items():
        moment = _moment(match, month_first)
        if moment is None:
            odd.add(text)
        else:
            moments[text] = moment
            zones.add((match["zone"] or "").replace(":", ""))
    if odd:
        if len(odd) > len(texts) * 0.4:
            return None
        return _Dates(None, "some dates don't exist", odd=odd)
    if len(zones) > 1:
        return _Dates(None, "its times are in more than one time zone")
    has_times = any(match["hour"] for match in matches.values())
    if has_times and all(moment.time() == datetime.min.time() for moment in moments.values()):
        has_times = False
    return _Dates(
        {
            text: moment.isoformat(sep=" ") if has_times else moment.date().isoformat()
            for text, moment in moments.items()
        },
        note,
        has_times,
        is_a_guess=is_a_guess,
    )


def _moment(match: re.Match[str], month_first: bool) -> datetime | None:
    parts = match.groupdict()
    if "name" in parts:
        name = match["name"].lower()
        name = "sep" if name == "sept" else name
        month = next((i for i, m in enumerate(_MONTHS, 1) if name in (m, m[:3])), 0)
        day = int(match["d"])
    elif "a" in parts:
        first, second = int(match["a"]), int(match["b"])
        day, month = (second, first) if month_first else (first, second)
    else:
        day, month = int(match["d"]), int(match["m"])
    year = int(match["y"])
    if len(match["y"]) == 2:
        # The same turning point Excel uses.
        year += 2000 if year < 30 else 1900
    hour = int(match["hour"] or 0)
    if match["half"]:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if match["half"].lower() == "pm" else 0)
    try:
        return datetime(
            year, month, day, hour, int(match["minute"] or 0), int(match["second"] or 0)
        )
    except ValueError:
        return None
