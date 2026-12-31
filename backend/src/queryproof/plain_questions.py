"""Plain questions: reads common typed questions without AI, as a choice from the menus.

"total sales by city" becomes: total, orders.total, grouped by customers.city. The menus then
write both queries, so every check still applies (docs/adr/0005).

One rule matters more than reading many questions: never answer a different one. So:

1. Every word must have a meaning here. One unknown word, such as "profit" or "except", and the
   question isn't understood.
2. Words are joined into a sentence only in the few ways listed under "Sentences".
3. All ways to read the question are worked out. If they lead to two different choices, it isn't
   understood either, and the choices are offered instead.

How it works: each word or phrase becomes a `Piece` with a one-letter code. "total sales by city"
becomes the text "HSBF", and a sentence is a regular expression over such letters.
"""

import calendar
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date
from difflib import get_close_matches
from itertools import islice

import duckdb

from queryproof import datasets, engine, menus
from queryproof.menus import BadChoice, FilterChoice, GroupChoice, How, MenuChoice, Op
from queryproof.models import Dataset, Definition, QueryPair
from queryproof.naming import in_words, is_amount, is_id, quote_name, quote_text, singular

# Longer questions are never common ones, and there would be too many ways to read them.
MAX_WORDS = 25
MAX_READINGS = 5_000
LONGEST_VALUE = 5
MAX_OFFERS = 3
# The API takes a choice of at most this many characters, and the words of one are its question.
MAX_LENGTH = 200


@dataclass(frozen=True)
class Understood:
    choice: MenuChoice
    pair: QueryPair

    @property
    def words(self) -> str:
        """How the question was read, in words."""
        return self.pair.question


@dataclass(frozen=True)
class NotUnderstood:
    # Questions that can be answered, to offer instead.
    closest: list[Understood] = field(default_factory=list)


def read(
    question: str, dataset: Dataset, definitions: list[Definition]
) -> Understood | NotUnderstood:
    words = _split(question)
    if words is None:
        return NotUnderstood()
    try:
        with engine.connect(dataset) as db:
            return _Reader(db, definitions).read(question, words)
    except engine.QueryFailed:
        return NotUnderstood()  # Looking for the values took too long.


# --- Words ----------------------------------------------------------------------------


@dataclass(frozen=True)
class _Word:
    text: str
    start: int
    end: int


_TOKEN = re.compile(r"\d{4}-\d{2}(?:-\d{2})?(?!\d)|\d+(?:,\d{3})*(?:\.\d+)?|[^\W\d_][\w]*|\S")
# These say nothing. Any other sign, such as % or +, does.
_IGNORED_SIGNS = set("?.!,;:'\"“”‘()")


def _split(question: str) -> list[_Word] | None:
    """The words, in small letters. None when there are too many."""
    text = question.replace("’", "'").casefold()
    if len(text) != len(question):
        text = question.lower()  # Rare letters grow. Their places in the question matter more.
        if len(text) != len(question):
            return None
    # "what's" is "what is", and "month-wise" is two words. "sales - returns" keeps its minus.
    text = re.sub(r"(?<=what)'(?=s\b)|(?<=\w)[-_](?=[^\W\d])", " ", text)
    words = []
    for match in _TOKEN.finditer(text):
        if match[0] not in _IGNORED_SIGNS:
            words.append(_Word(match[0], match.start(), match.end()))
            if len(words) > MAX_WORDS:
                return None
    return words


def _plural(word: str) -> str:
    if re.search(r"[^aeiou]y$", word):
        return word[:-1] + "ies"
    return word + ("es" if re.search(r"(s|x|z|ch|sh)$", word) else "s")


def _forms(phrase: str) -> set[str]:
    """A name as people may write it: its last word can be one or many."""
    first, _, last = phrase.rpartition(" ")
    before = f"{first} " if first else ""
    one = singular(last)
    return {before + last, before + one, before + _plural(one)}


# --- Pieces ---------------------------------------------------------------------------

type _Name = tuple[str, str]  # A table and a column.


@dataclass(frozen=True)
class _Piece:
    """A phrase with one meaning. The code says what kind. The rest depends on the kind."""

    code: str
    said: str = ""
    # A: amounts. F: fields. V: the columns with this value, each with its spelling there.
    names: tuple[_Name, ...] = ()
    values: tuple[tuple[_Name, str], ...] = ()
    table: str = ""
    op: Op = "="
    # Y, K, D: a year, a month and a day. A missing year is 0. N: a number. k: how many.
    year: int = 0
    month: int = 0
    day: int = 0
    number: float = 0
    highest: bool = True
    yes: bool = True


# These say nothing, so they are dropped. Think twice before adding one: "all" is fine, "only"
# isn't.
_FILLERS = set("the a an our my we i us did do does have has had there please what all".split())
_FILLERS |= {"in total", "overall", "altogether"}
# Phrases that mean the same in every dataset.
_PHRASES: dict[str, str] = {
    # Asking to be shown something isn't asking how many there are.
    "Z": "show/show me/give me/tell me/find/get/calculate/i want/i need",
    "I": "is/are/was/were",
    "Q": "which/what",
    "H": "total/sum/how much/sum of/total of",
    "J": "average/avg/mean/average of/mean of",
    "C": "how many/number of/count of/count/no of/total number of/total count of",
    "B": "by/for each/for every/in each/in every/grouped by",
    "b": "per/each",
    "w": "wise",
    "M": "month/months",
    "m": "monthly",
    "P": "in/for/at/of/during/on/within",
    "p": "from",
    "R": "where/with/whose/having",
}
_OPS: dict[Op, str] = {
    ">": "above/over/more than/greater than/higher than",
    ">=": "at least",
    "<": "below/under/less than/fewer than/lower than",
    "<=": "at most",
}
_DATE_OPS: dict[Op, str] = {
    ">": "after/later than",
    ">=": "since/on or after",
    "<": "before/earlier than",
    "<=": "on or before",
}
# X fits a count or an amount: "most orders". x only an amount: "highest sales".
_EXTREMES = {
    ("X", True): "most/the most",
    ("X", False): "least/the least/fewest",
    ("x", True): "highest",
    ("x", False): "lowest",
}
_NUMBER_WORDS = "one two three four five six seven eight nine ten".split()
_MONTHS = {name.lower(): n for n, name in enumerate(calendar.month_name) if name}
_MONTHS |= {name.lower(): n for n, name in enumerate(calendar.month_abbr) if name} | {"sept": 9}
_YES_NO = {"true": True, "yes": True, "false": False, "no": False}

# Words for the money that came in. A dataset that has only one of them means that one.
_SALES = {"sales", "sale", "revenue", "revenues", "turnover"}
# "Are orders cancelled?" wants a yes or a no, and "which orders" wants a list. A number would
# answer neither.
_ASKS_YES_OR_NO = set("is are was were do does did has have had".split())
_ASKS_FOR_A_LIST = {"what", "which"}
# "Orders by city" means how many. "Payments by city" could be the amount, so it isn't guessed.
_COUNTED = set(
    """
    order customer client user member person employee student patient item product ticket booking
    visit event call job account delivery shipment trip flight match game lead
    """.split()
)
# "How many items" could mean rows or pieces when the table also says how many of each.
_QUANTITIES = re.compile(r"(^|_)(qty|quantity|units|pieces)$")


def _fixed_phrases() -> dict[str, list[_Piece]]:
    found: dict[str, list[_Piece]] = {}

    def add(phrases: str, piece: _Piece) -> None:
        for phrase in phrases.split("/"):
            found.setdefault(phrase, []).append(replace(piece, said=phrase))

    for word in _FILLERS:
        add(word, _Piece(""))
    for code, phrases in _PHRASES.items():
        add(phrases, _Piece(code))
    for op, phrases in _OPS.items():
        add(phrases, _Piece("O", op=op))
    for op, phrases in _DATE_OPS.items():
        add(phrases, _Piece("L", op=op))
    for (code, highest), phrases in _EXTREMES.items():
        add(phrases, _Piece(code, highest=highest))
    for word, yes in _YES_NO.items():
        add(word, _Piece("U", yes=yes))
    for word, month in _MONTHS.items():
        add(word, _Piece("K", month=month))
    return found


_FIXED = _fixed_phrases()

# --- Sentences ------------------------------------------------------------------------
#
#   H total     J average    C how many    A an amount    S sales, or a defined word
#   v sold      T a table    F a field     V a value      U yes or no
#   B by        b per        w wise        M month        m monthly
#   P in        p from       R where       I is           O above, below    N a number
#   K a month   Y a year     D a day       L after, before
#   Q which     X most       x highest     k top 5        Z show me

# What to work out. It can have one value or month in front: "cancelled orders".
_AMOUNT = r"(?:[HJ][PI]?(?P<adj1>[VK])?[AS]|(?P<adj2>[VK])?S)(?:PT)?"
_COUNT = r"(?:CP?|HCP?)(?P<adj3>[VK])?T"
_IMPLIED = r"(?P<adj4>[VK])?(?P<implied>T)"
_BARE_TOTAL = r"H(?P<adj5>[VK])?(?P<all>T)"
_VERB = r"HI?v"
_MEASURE = f"(?P<measure>{_AMOUNT}|{_COUNT}|{_IMPLIED}|{_BARE_TOTAL}|{_VERB})"

_GROUP = r"(?:B(?P<by>[FT])|B(?P<month>M)(?:PF)?|b(?P<per>[FTM]))"
_FILTER = (
    r"(?:[PpRI]?V|[PR]?FI?V|[PR]?VF|RFI?U|R?FI?ON|RFIN"
    r"|PK|PY|PD|LD|RFI?LD|RFID|RFI?P[KY])"
)
_TAIL = f"(?:{_GROUP}(?P<f1>{_FILTER})?|(?P<f2>{_FILTER})(?:{_GROUP.replace('?P<', '?P<z')})?)?"
_EXTREME = r"(?P<extreme>[Xx])"

_SENTENCES = [
    # "What are total sales by city", "how many orders were cancelled in March"
    re.compile(f"I?(?P<show>Z)?(?P<monthly>m)?{_MEASURE}I?{_TAIL}"),
    # "City wise total sales"
    re.compile(f"Z?(?P<wise>[FTM])w{_MEASURE}(?P<f1>{_FILTER})?"),
    re.compile(f"I?Z?{_MEASURE}(?P<wise>[FTM])w(?P<f1>{_FILTER})?"),
    # "Which city sold the most in February"
    re.compile(f"Q(?P<which>[FTM])(?P<measure>v){_EXTREME}(?P<f1>{_FILTER})?"),
    # "Which city has the highest average price"
    re.compile(f"Q(?P<which>[FTM])I?{_EXTREME}{_MEASURE}(?P<f1>{_FILTER})?"),
    # "Top 5 cities by sales", "top 5 customers with the most orders"
    re.compile(
        f"I?Z?(?P<few>k)(?P<which>[FTM])(?P<f1>{_FILTER})?(?:B|R{_EXTREME}){_MEASURE}"
        f"(?P<f2>{_FILTER})?"
    ),
]


@dataclass(frozen=True)
class _Reading:
    """One way to read the question, before looking at how the tables connect."""

    how: How
    table: str
    column: str | None
    group: _Piece | None = None
    # For "month of order date".
    group_field: _Piece | None = None
    filter: tuple[_Piece, ...] = ()
    top: int | None = None
    highest: bool = True


class _Reader:
    def __init__(self, db: duckdb.DuckDBPyConnection, definitions: list[Definition]) -> None:
        self._db = db
        self._definitions = definitions
        self._tables = datasets.read_tables(db)
        self._links = datasets.find_links(db, self._tables)
        self._kinds = {(t.name, c.name): c.type for t in self._tables for c in t.columns}
        self._names = self._name_phrases()
        self._asks_for_a_list = False

    def read(self, question: str, words: list[_Word]) -> Understood | NotUnderstood:
        found = self._pieces(question, words)
        first = words[0].text if words else ""
        self._asks_for_a_list = first in _ASKS_FOR_A_LIST
        readings = [] if first in _ASKS_YES_OR_NO else self._all_readings(found)
        if len(readings) == 1:
            return readings[0]
        closest = readings or self._after_correcting(question, words, found)
        return NotUnderstood((closest or self._guesses(found))[:MAX_OFFERS])

    def _all_readings(self, found: list[list[tuple[int, _Piece]]]) -> list[Understood]:
        choices = {choice.model_dump_json(): choice for choice in self._choices(found)}
        return [one for choice in choices.values() if (one := self._written(choice))]

    def _written(self, choice: MenuChoice) -> Understood | None:
        try:
            pair = menus.write(self._tables, self._links, self._definitions, choice)
        except BadChoice:
            return None
        return Understood(choice, pair) if len(pair.question) <= MAX_LENGTH else None

    # What the words can mean

    def _name_phrases(self) -> dict[str, list[_Piece]]:
        """The words for this dataset's tables, columns and definitions."""
        found: dict[str, list[_Piece]] = {}

        def add(phrase: str, piece: _Piece) -> None:
            for form in _forms(phrase.casefold()):
                pieces = found.setdefault(form, [])
                same = next(
                    (p for p in pieces if p.code == piece.code and p.code in ("A", "S", "F")), None
                )
                if same is None:
                    pieces.append(piece)
                elif piece.names[0] not in same.names:
                    both = _Piece(piece.code, names=same.names + piece.names)
                    pieces[pieces.index(same)] = both

        active = [d for d in self._definitions if d.on]
        times_defined = [(d.table, d.column) for d in active]
        amounts = [
            name
            for name, kind in self._kinds.items()
            # With two definitions of one amount, no word says which is meant.
            if kind == "number" and is_amount(name[1]) and times_defined.count(name) < 2
        ]
        for name in amounts:
            for phrase in self._field_phrases(name):
                add(phrase, _Piece("A", names=(name,)))
        for name in self._kinds:
            for phrase in self._field_phrases(name):
                add(phrase, _Piece("F", names=(name,)))

        money: dict[str, list[_Name]] = {}
        for definition in active:
            if (definition.table, definition.column) in amounts:
                word = " ".join(definition.word.casefold().split())
                add(word, _Piece("S", names=((definition.table, definition.column),)))
                money.setdefault(word, []).append((definition.table, definition.column))
        for name in amounts:
            for phrase in self._field_phrases(name):
                if phrase in _SALES:
                    add(phrase, _Piece("S", names=(name,)))
                    money.setdefault(phrase, []).append(name)
        meant = tuple(dict.fromkeys(n for word in money if word in _SALES for n in money[word]))
        if meant:
            for word in _SALES - {form for used in money for form in _forms(used)}:
                found.setdefault(word, []).append(_Piece("S", names=meant))
            for word in ("sold", "sell"):
                found.setdefault(word, []).append(_Piece("v", names=meant))

        for table, phrases in self._table_phrases().items():
            for phrase in phrases:
                add(phrase, _Piece("T", table=table))
        return found

    def _field_phrases(self, name: _Name) -> set[str]:
        """orders.total is "total" or "order total". orders.order_total is the same two."""
        table, column = in_words(singular(name[0])), in_words(name[1])
        if column.startswith(f"{table} "):
            return {column, column.removeprefix(f"{table} ")}
        return {column, f"{table} {column}"}

    def _table_phrases(self) -> dict[str, set[str]]:
        """practice_orders is also "orders", when no other table could be meant."""
        short: dict[str, str] = {}
        for table in self._tables:
            words = [w for w in table.name.split("_") if not w.isdigit()]
            has_quantity = any(_QUANTITIES.search(column.name) for column in table.columns)
            if words and not (has_quantity and len(words) > 1):
                short[table.name] = singular(words[-1])
        ends = list(short.values()) + [singular(t.name) for t in self._tables if "_" not in t.name]
        phrases = {}
        for table in self._tables:
            phrases[table.name] = {in_words(table.name)}
            one = short.get(table.name)
            others = {singular(t.name) for t in self._tables if t is not table}
            if one and ends.count(one) - (one == singular(table.name)) == 1 and one not in others:
                phrases[table.name].add(one)
        return phrases

    def _pieces(self, question: str, words: list[_Word]) -> list[list[tuple[int, _Piece]]]:
        """For each word, the pieces that start there, each with how many words it takes."""
        found: list[list[tuple[int, _Piece]]] = [[] for _ in words]
        longest = max(len(phrase.split()) for phrase in [*_FIXED, *self._names])
        slices: dict[str, list[tuple[int, int]]] = {}
        for start in range(len(words)):
            for size in range(1, min(longest, len(words) - start) + 1):
                phrase = " ".join(word.text for word in words[start : start + size])
                for piece in _FIXED.get(phrase, []) + self._names.get(phrase, []):
                    found[start].append((size, replace(piece, said=phrase)))
            for size, piece in _dates_and_numbers([w.text for w in words[start:]]):
                found[start].append((size, piece))
            for size in range(1, min(LONGEST_VALUE, len(words) - start) + 1):
                if size > 1 or words[start].text not in _FILLERS:
                    text = question[words[start].start : words[start + size - 1].end]
                    text = " ".join(text.lower().split())
                    slices.setdefault(text, []).append((start, size))
        for text, values in self._values(list(slices)).items():
            for start, size in slices[text]:
                found[start].append((size, _Piece("V", values=tuple(values.items()))))
        return found

    def _values(self, texts: list[str]) -> dict[str, dict[_Name, str]]:
        """Which columns hold these texts, ignoring capitals and outer spaces. When a column has
        several spellings, the most common one, and the spelling check then shows the others."""
        found: dict[str, dict[_Name, str]] = {}
        wanted = ", ".join(quote_text(text) for text in texts)
        for table in self._tables:
            columns = [c.name for c in table.columns if c.type == "text"]
            if not columns or not texts:
                continue
            plain = [f"lower(trim({quote_name(column)}))" for column in columns]
            source = quote_name(table.name)
            # One pass over the table first, because most columns hold none of them.
            tests = ", ".join(f"bool_or({text} IN ({wanted}))" for text in plain)
            [holds] = engine.run(self._db, f"SELECT {tests} FROM {source}", seconds=2).rows
            for column, text, is_there in zip(columns, plain, holds, strict=True):
                if not is_there:
                    continue
                name = quote_name(column)
                rows = engine.run(
                    self._db,
                    f"SELECT {text}, {name} FROM {source} WHERE {text} IN ({wanted}) "
                    f"GROUP BY ALL ORDER BY COUNT(*) DESC, {name}",
                    seconds=2,
                ).rows
                for value, spelling in rows:
                    found.setdefault(str(value), {}).setdefault((table.name, column), str(spelling))
        return found

    # From pieces to choices

    def _choices(self, found: list[list[tuple[int, _Piece]]]) -> Iterator[MenuChoice]:
        for pieces in islice(_ways(found, 0), MAX_READINGS + 1):
            codes = "".join(piece.code for piece in pieces)
            for sentence in _SENTENCES:
                if match := sentence.fullmatch(codes):
                    for reading in self._readings(match, pieces):
                        yield from self._resolve(reading)

    def _readings(self, match: re.Match[str], pieces: list[_Piece]) -> Iterator[_Reading]:
        parts = match.groupdict()

        def piece(*names: str) -> _Piece | None:
            place = next((match.start(name) for name in names if parts.get(name)), None)
            return None if place is None else pieces[place]

        def span(name: str) -> tuple[_Piece, ...]:
            return tuple(pieces[match.start(name) : match.end(name)]) if parts.get(name) else ()

        measure = span("measure")
        codes = "".join(p.code for p in measure)
        how: How = "average" if "J" in codes else "count" if "C" in codes else "total"
        few, extreme = piece("few"), piece("extreme")
        adjective = piece("adj1", "adj2", "adj3", "adj4", "adj5")
        filters = [f for f in (span("f1"), span("f2"), (adjective,) if adjective else ()) if f]
        if len(filters) > 1:
            return  # The menus have room for one.

        group = piece("by", "zby", "month", "zmonth", "per", "zper", "wise", "which", "monthly")
        if group and group.code == "m":
            if piece("by", "zby", "month", "zmonth", "per", "zper"):
                return
            group = _Piece("M")
        averaged_per = parts.get("per") or parts.get("zper") or parts.get("monthly")
        if how == "average" and averaged_per:
            return  # "Average sales per month" could be the average of the months' totals.

        group_field = None
        for name in ("month", "zmonth"):
            # The field in "by month of order date" comes two places after "month".
            place = match.end(name) if parts.get(name) else len(pieces)
            if match.string[place : place + 2] == "PF":
                group_field = pieces[place + 1]

        top, highest = None, True
        if few:
            top, highest = int(few.number), few.highest
            if extreme and extreme.highest != highest:
                return
        elif extreme:
            assert group is not None
            if group.said != singular(group.said):
                return  # "Which cities" asks for several, but not how many.
            top, highest = 1, extreme.highest

        for table, column, chosen_how in self._measures(measure, how, match, extreme):
            yield _Reading(
                how=chosen_how,
                table=table,
                column=column,
                group=group,
                group_field=group_field,
                filter=filters[0] if filters else (),
                top=top,
                highest=highest,
            )

    def _measures(
        self, measure: tuple[_Piece, ...], how: How, match: re.Match[str], extreme: _Piece | None
    ) -> Iterator[tuple[str, str | None, How]]:
        parts = match.groupdict()
        tables = [p.table for p in measure if p.code == "T"]
        for piece in measure:
            if piece.code in ("A", "S", "v"):
                for table, column in piece.names:
                    # "Total price in order items" also names the table.
                    if not tables or tables == [table]:
                        yield table, column, how
                return
        [table] = tables
        if parts.get("all"):
            # "Total orders" could be their number or their value, unless there is no value.
            if self._amounts_in(table):
                return
        elif parts.get("implied"):
            counted = singular(table).split("_")[-1] in _COUNTED or not self._amounts_in(table)
            has_tail = (
                parts.get("which") or parts.get("wise") or match.end("measure") < len(match.string)
            )
            if not counted or not (has_tail or parts.get("adj4") or parts.get("monthly")):
                return
            if self._asks_for_a_list and not extreme:
                return
            if parts.get("show") or parts.get("per") or parts.get("zper"):
                return
            if extreme and extreme.code == "x":
                return  # "The highest orders" isn't about how many.
        yield table, None, "count"

    def _amounts_in(self, table: str) -> list[str]:
        return [
            column
            for (name, column), kind in self._kinds.items()
            if name == table and kind == "number" and is_amount(column)
        ]

    def _resolve(self, reading: _Reading) -> Iterator[MenuChoice]:
        """Find the columns that the group and the filter mean, seen from the measure's table."""
        groups: list[_Name | None] = [None]
        if reading.group:
            groups = list(self._groups(reading.table, reading.group, reading.group_field))
        filters: list[FilterChoice | None] = [None]
        if reading.filter:
            filters = list(self._filters(reading.table, reading.filter))
        for group in groups:
            for chosen in filters:
                yield MenuChoice(
                    how=reading.how,
                    table=reading.table,
                    column=reading.column,
                    group=GroupChoice(table=group[0], column=group[1]) if group else None,
                    filter=chosen,
                    top=reading.top,
                    highest=reading.highest,
                )

    def _near(self, table: str) -> list[str]:
        """This table, and those where each of its rows has one match. Through any other link,
        "sales for Kitchen" would mean whole orders that have something from Kitchen in them."""
        return [table] + [link.to_table for link in self._links if link.table == table]

    def _reachable(self, table: str, names: Iterable[_Name]) -> list[_Name]:
        """The names near this table. Its own column wins from another table's."""
        near = [name for name in names if name[0] in self._near(table)]
        return [name for name in near if name[0] == table] or near

    def _groups(self, table: str, group: _Piece, month_of: _Piece | None) -> Iterator[_Name]:
        if group.code == "M":
            names = month_of.names if month_of else tuple(self._kinds)
            dates = [name for name in names if self._kinds[name] == "date"]
            yield from self._reachable(table, dates)
        elif group.code == "F":
            for name in self._reachable(table, group.names):
                # The menus group dates by month, and "by order date" means by day.
                if self._kinds[name] in ("text", "yes_no") and not is_id(name[1]):
                    yield name
        elif group.table != table and group.table in self._near(table):
            # "By customer" means by name, but only when two customers never share one.
            column = self._name_column(group.table)
            if column and self._is_unique(group.table, column):
                yield group.table, column

    def _name_column(self, table: str) -> str | None:
        for column in ("name", f"{singular(table)}_name", "full_name", "title"):
            if self._kinds.get((table, column)) == "text":
                return column
        return None

    def _is_unique(self, table: str, column: str) -> bool:
        name = quote_name(column)
        sql = f"SELECT COUNT(*) = COUNT(DISTINCT lower(trim({name}))) FROM {quote_name(table)}"
        return bool(engine.run(self._db, sql, seconds=2).rows[0][0])

    def _filters(self, table: str, pieces: tuple[_Piece, ...]) -> Iterator[FilterChoice]:
        by_code = {piece.code: piece for piece in pieces}
        named = by_code.get("F")
        op: Op = by_code["L"].op if "L" in by_code else by_code["O"].op if "O" in by_code else "="

        if value := by_code.get("V"):
            holders = dict(value.values)
            if named:
                names = [n for n in self._reachable(table, named.names) if n in holders]
            else:
                # The same word in two columns is two meanings, even if one is out of reach.
                names = [n for n in holders if n[0] in self._near(table)]
                if len(holders) > len(names):
                    return
            for name in names:
                if self._can_filter(table, name):
                    yield _filter(name, "=", holders[name])
            return

        kind = "yes_no" if "U" in by_code else "number" if "N" in by_code else "date"
        names = [name for name in (named.names if named else self._kinds)]
        # First what the words name, then its kind: "where total is yes" has no answer.
        near = self._reachable(table, [n for n in names if named or self._kinds[n] == kind])
        for name in near:
            if self._kinds[name] != kind or not self._can_filter(table, name):
                continue
            if yes_no := by_code.get("U"):
                yield _filter(name, "=", "true" if yes_no.yes else "false")
            elif number := by_code.get("N"):
                whole = number.number.is_integer()
                yield _filter(name, op, int(number.number) if whole else number.number)
            elif year := by_code.get("Y"):
                yield _filter(name, "during", str(year.year))
            elif month := by_code.get("K"):
                if known := month.year or self._year_of(name, month.month):
                    yield _filter(name, "during", f"{known}-{month.month:02}")
            elif day := by_code.get("D"):
                known = day.year or self._year_of(name, day.month)
                try:
                    yield _filter(name, op, date(known or 0, day.month, day.day).isoformat())
                except ValueError:
                    continue  # No year, or no such day.

    def _can_filter(self, table: str, name: _Name) -> bool:
        return name[0] == table or not is_id(name[1])

    def _year_of(self, name: _Name, month: int) -> int | None:
        """The year of a month without one: the only year in which the data could have it."""
        column = quote_name(name[1])
        sql = f"SELECT MIN({column}), MAX({column}) FROM {quote_name(name[0])}"
        first, last = engine.run(self._db, sql, seconds=2).rows[0]
        if first is None or last is None:
            return None
        start, end = str(first)[:7], str(last)[:7]
        years = range(int(start[:4]), int(end[:4]) + 1)
        if len(years) > 1:
            covered = [year for year in years if start <= f"{year}-{month:02}" <= end]
        else:
            # A month outside the data is still that year's. The dates check says it's missing.
            covered = list(years)
        return covered[0] if len(covered) == 1 else None

    # What to offer when it isn't understood

    def _after_correcting(
        self, question: str, words: list[_Word], found: list[list[tuple[int, _Piece]]]
    ) -> list[Understood]:
        """The readings if unknown words were typing mistakes. Only offered, never answered."""
        known = {w for phrase in [*_FIXED, *self._names] for w in phrase.split() if len(w) > 3}
        covered = {
            place
            for start, pieces in enumerate(found)
            for size, _ in pieces
            for place in range(start, start + size)
        }
        corrected = question
        for place in reversed(range(len(words))):
            word = words[place]
            if place in covered or len(word.text) < 4:
                continue
            close = get_close_matches(word.text, known, n=1, cutoff=0.8)
            if not close:
                return []
            corrected = corrected[: word.start] + close[0] + corrected[word.end :]
        new_words = _split(corrected)
        if corrected == question or new_words is None:
            return []
        return self._all_readings(self._pieces(corrected, new_words))

    def _guesses(self, found: list[list[tuple[int, _Piece]]]) -> list[Understood]:
        """Questions that use the words that were recognised, whatever the rest said."""
        pieces = [piece for starting in found for _, piece in starting]
        codes = {piece.code for piece in pieces}
        hows: list[How] = ["total"] if "H" in codes else []
        hows += ["average"] if "J" in codes else []

        measures: list[tuple[How, str, str | None]] = []
        amounts = [name for p in pieces if p.code in ("S", "A", "v") for name in p.names]
        for how in hows or ["total", "average"]:
            measures += [(how, table, column) for table, column in amounts]
        for piece in pieces:
            if piece.code == "T":
                measures.append(("count", piece.table, None))
                if not amounts and hows:
                    columns = self._amounts_in(piece.table)[:2]
                    measures += [(how, piece.table, column) for how in hows for column in columns]
        if "C" in codes and not measures:
            holders = [name for p in pieces if p.code == "V" for name, _ in p.values]
            amounts = [(d.table, d.column) for d in self._definitions if d.on]
            measures = [("count", table, None) for table, _ in holders + amounts]
        if not measures and codes & {"V", "F", "M", "K", "Y", "D"}:
            measures = [("total", d.table, d.column) for d in self._definitions if d.on]
        if "C" in codes:
            measures.sort(key=lambda one: one[0] != "count")

        offers: dict[str, Understood] = {}
        for detail in (True, False):
            for how, table, column in dict.fromkeys(measures):
                plain = MenuChoice(how=how, table=table, column=column)
                for choice in self._with_details(plain, pieces) if detail else [plain]:
                    if len(offers) < MAX_OFFERS and (offer := self._written(choice)):
                        offers.setdefault(offer.words, offer)
        return list(offers.values())

    def _with_details(self, plain: MenuChoice, pieces: list[_Piece]) -> Iterator[MenuChoice]:
        """The measure with the first group and filter that fit it. Nothing when none do."""
        group = chosen = None
        used: set[_Name] = {(plain.table, plain.column or "")}
        for piece in pieces:
            if piece.code in ("V", "K", "Y") and not chosen:
                chosen = next(self._filters(plain.table, (piece,)), None)
            elif piece.code in ("F", "M", "m", "T") and not group:
                by = replace(piece, code="M") if piece.code == "m" else piece
                names = list(self._groups(plain.table, by, None))
                if not names and piece.code == "T" and piece.table in self._near(plain.table)[1:]:
                    column = self._name_column(piece.table)
                    names = [(piece.table, column)] if column else []
                if names and names[0] not in used:
                    group = GroupChoice(table=names[0][0], column=names[0][1])
        if group and chosen and (group.table, group.column) == (chosen.table, chosen.column):
            group = None
        if group or chosen:
            yield plain.model_copy(update={"group": group, "filter": chosen})


def _ways(found: list[list[tuple[int, _Piece]]], start: int) -> Iterator[list[_Piece]]:
    """Every way to divide the words from `start` on into pieces, leaving no word out."""
    if start == len(found):
        yield []
        return
    for size, piece in found[start]:
        for rest in _ways(found, start + size):
            yield [piece, *rest] if piece.code else rest


def _filter(name: _Name, op: Op, value: str | int | float) -> FilterChoice:
    return FilterChoice(table=name[0], column=name[1], op=op, value=value)


def _dates_and_numbers(words: list[str]) -> Iterator[tuple[int, _Piece]]:
    """The dates and numbers that start at the first word, each with how many words it takes."""
    first = words[0]
    if match := re.fullmatch(r"(\d{4})-(\d\d)(?:-(\d\d))?", first):
        year, month, day = (int(part or 0) for part in match.groups())
        yield 1, _Piece("D" if day else "K", year=year, month=month, day=day)
    if re.fullmatch(r"(19|20)\d\d", first):
        yield 1, _Piece("Y", year=int(first))
    if re.fullmatch(r"[\d,]+(\.\d+)?", first):
        yield 1, _Piece("N", number=float(first.replace(",", "")))

    # "1 March 2026", "1st March", "March 1, 2026", "March 2026"
    text = " ".join(words[:4])
    names = "|".join(_MONTHS)
    for pattern in (
        rf"(?P<day>\d{{1,2}}) ?(?:st|nd|rd|th)? (?:of )?(?P<month>{names})(?: (?P<year>\d{{4}}))?",
        rf"(?P<month>{names}) (?P<day>\d{{1,2}})(?: ?(?:st|nd|rd|th))?(?: (?P<year>\d{{4}}))?",
        rf"(?P<month>{names}) (?P<day>)(?P<year>\d{{4}})",
    ):
        if found := re.match(pattern + r"(?= |$)", text):
            yield (
                len(found[0].split()),
                _Piece(
                    "D" if found["day"] else "K",
                    year=int(found["year"] or 0),
                    month=_MONTHS[found["month"]],
                    day=int(found["day"] or 0),
                ),
            )
    if first in ("top", "bottom") and len(words) > 1:
        count = words[1]
        number = _NUMBER_WORDS.index(count) + 1 if count in _NUMBER_WORDS else 0
        number = int(count) if re.fullmatch(r"\d{1,3}", count) else number
        if 1 <= number <= 100:
            yield 2, _Piece("k", number=number, highest=first == "top")
