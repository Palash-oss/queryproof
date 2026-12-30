"""Check: Only reads data.

Reads the SQL with a real parser and stops anything except one query that reads the dataset's
own tables. Tables are an allowlist: a name that isn't in the dataset is refused, which also
refuses file paths and the database's internal tables. Functions that produce rows are an
allowlist too. Ordinary functions are refused when they reach files, settings or the server.

This is one of two defences. `engine` locks the database down as well.
"""

import re
from dataclasses import dataclass

import duckdb
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

# How the finding starts when the SQL has a typing mistake, rather than being refused.
UNREADABLE = "This couldn't be read as"
LONGEST_QUERY = 20_000

ROW_FUNCTIONS = {"unnest", "explode", "generate_series", "range"}

REFUSED_FUNCTIONS = {
    # Settings, variables and who is connected.
    "current_setting",
    "set_config",
    "getenv",
    "getvariable",
    "current_catalog",
    "current_connection_id",
    "current_database",
    "current_query",
    "current_query_id",
    "current_role",
    "current_schema",
    "current_schemas",
    "current_transaction_id",
    "current_user",
    "current_version",
    "get_block_size",
    "in_search_path",
    "session_user",
    "txid_current",
    "user",
    "version",
    # Things that act rather than read.
    "currval",
    "nextval",
    "setseed",
    "setval",
    "sleep_ms",
    "write_log",
    # SQL or files hidden inside a function.
    "copy_database",
    "glob",
    "import_database",
    "json_deserialize_sql",
    "json_execute_serialized_sql",
    "json_serialize_plan",
    "json_serialize_sql",
    "load_extension",
    "query",
    "query_table",
    "seq_scan",
    "sniff_csv",
    "which_secret",
}
REFUSED_PREFIXES = (
    "delta_",
    "duckdb_",
    "enable_",
    "disable_",
    "has_any_column_privilege",
    "http",
    "iceberg_",
    "inet_",
    "load_aws",
    "mysql_",
    "parquet_",
    "pg_",
    "postgres_",
    "pragma_",
    "read_",
    "register_",
    "sqlite_",
    "st_read",
)
REFUSED_ENDINGS = ("_scan", "_privilege")

# Parts that change something, wherever they are in the query.
CHANGING_PARTS = (
    exp.DML,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Copy,
    exp.Attach,
    exp.Detach,
    exp.Pragma,
    exp.Set,
    exp.Use,
)


class Stopped(Exception):
    """The query isn't allowed to run. The message says why, in plain words."""


@dataclass(frozen=True)
class SafeQuery:
    sql: str
    tree: exp.Expr


def clean(sql: str) -> str:
    """Take the SQL out of a code fence, as copied from a chat, and drop a last semicolon."""
    text = sql.replace("\r\n", "\n").strip().lstrip("\ufeff")
    fenced = re.findall(r"```[^\n`]*\n(.*?)```", text, flags=re.DOTALL)
    if len(fenced) == 1:
        text = fenced[0]
    elif text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?|```$", "", text)
    elif len(text) > 1 and text[0] == text[-1] == "`":
        text = text.strip("`")
    return re.sub(r"[\s;]+$", "", text).strip("\n")


def check_only_reads(db: duckdb.DuckDBPyConnection, sql: str, tables: set[str]) -> SafeQuery:
    """Return the parsed query, or raise `Stopped`. `tables` are the dataset's, in lower case."""
    text = clean(sql)
    if not text.strip():
        raise Stopped("There is no query here.")
    if len(text) > LONGEST_QUERY:
        raise Stopped(f"This query is longer than {LONGEST_QUERY:,} characters.")
    tree = _parse_one_statement(text)
    _refuse_changes(tree)
    _refuse_functions(tree)
    _refuse_other_tables(tree, tables)
    _ask_the_database_too(db, text)
    return SafeQuery(sql=text, tree=tree)


def _parse_one_statement(text: str) -> exp.Expr:
    try:
        statements = [s for s in sqlglot.parse(text, read="duckdb") if s is not None]
    except (SqlglotError, RecursionError) as error:
        first_word = text.split(None, 1)[0].upper()
        if first_word in ("SELECT", "WITH", "FROM", "VALUES", "("):
            raise Stopped(f"{UNREADABLE} SQL. Check it for a typing mistake.") from error
        raise Stopped(f"{UNREADABLE} a query. Start with SELECT or WITH.") from error
    statements = [s for s in statements if not isinstance(s, exp.Semicolon)]
    if not statements:
        raise Stopped("There is no query here.")
    if len(statements) > 1:
        raise Stopped(f"This has {len(statements)} statements. Only one query can run at a time.")
    statement = statements[0]
    if not isinstance(statement, exp.Query | exp.Values):
        first_word = re.split(r"[\s(;]", text.lstrip("( \n"), maxsplit=1)[0].upper()
        raise Stopped(f"{first_word} isn't allowed. Only a query that reads data can run.")
    return statement


def _refuse_changes(tree: exp.Expr) -> None:
    if tree.find(exp.Into):
        raise Stopped("SELECT INTO creates a table. Only a query that reads data can run.")
    changing = tree.find(*CHANGING_PARTS)
    if changing:
        raise Stopped(
            f"Part of this query is {changing.key.upper()}, which can change data or settings."
        )
    if tree.find(exp.Describe, exp.Summarize, exp.Show):
        raise Stopped("This describes the database. Only a query that reads data can run.")


def _refuse_functions(tree: exp.Expr) -> None:
    for function in tree.find_all(exp.Func):
        for name in function_names(function):
            if (
                name in REFUSED_FUNCTIONS
                or name.startswith(REFUSED_PREFIXES)
                or name.endswith(REFUSED_ENDINGS)
            ):
                raise Stopped(
                    f"The function {name} can reach files, settings or the server, "
                    "so it isn't allowed."
                )


def function_names(function: exp.Expr) -> set[str]:
    if isinstance(function, exp.Anonymous | exp.AnonymousAggFunc):
        return {function.name.lower()}
    if isinstance(function, exp.Func):
        return {name.lower() for name in function.sql_names()}
    return set()


def _refuse_other_tables(tree: exp.Expr, tables: set[str]) -> None:
    for source in tree.find_all(exp.Table, exp.Lateral):
        producer = source.this
        if isinstance(producer, exp.Func):
            if not function_names(producer) & ROW_FUNCTIONS:
                name = min(function_names(producer))
                raise Stopped(f"The function {name} can't be used as a table here.")
            continue
        if not isinstance(source, exp.Table):
            continue
        name = source.name.lower()
        if source.catalog or source.db.lower() not in ("", "main"):
            raise Stopped(f"{_dotted(source)} isn't a table in this dataset.")
        if name in tables or (not source.db and _is_named_in_with(source, name)):
            continue
        if re.search(r"[/\\:*?]|\.\w+$", name):
            raise Stopped("This reads a file. Only the tables in this dataset can be read.")
        raise Stopped(f"There is no table called {source.name} in this dataset.")


def _dotted(source: exp.Table) -> str:
    return ".".join(part for part in (source.catalog, source.db, source.name) if part)


def _is_named_in_with(source: exp.Table, name: str) -> bool:
    """True when a WITH around this table defines the name."""
    around = source.parent
    while around is not None:
        with_clause = around if isinstance(around, exp.With) else around.args.get("with_")
        if with_clause and name in {cte.alias.lower() for cte in with_clause.expressions}:
            return True
        around = around.parent
    return False


def _ask_the_database_too(db: duckdb.DuckDBPyConnection, text: str) -> None:
    """DuckDB's own parser must also see one SELECT, in case the two parsers ever disagree."""
    try:
        statements = db.extract_statements(text)
    except duckdb.Error:
        return  # DuckDB can't read it, so it can't run it. Running it gives a proper error.
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise Stopped("Only a query that reads data can run.")
