"""Checks for callback functions: Python functions SQLite calls while it reads the rows,
over an in-memory copy of the toy database's `graph` table."""

import contextlib
import dataclasses
import sqlite3
from pathlib import Path

import pytest

from bridge_mcp import databases
from bridge_mcp.connection import open_read_only
from bridge_mcp.mathql.database import CallbackFunction
from bridge_mcp.mathql.errors import MathQLError
from bridge_mcp.mathql.execute import register_callbacks, run_query, safe_alias_predicate
from bridge_mcp.mathql.tools import _database_section
from bridge_mcp.mathql.types import BoolType, IntType, ListType
from tests.toy import DATABASE as TOY
from tests.toy import double

ROWS = (
    ("A_", 2, 1, "[2,1]"),
    ("Bw", 3, 1, "[3,2,1]"),
    ("C~", 4, 0, "[4,3,2,1]"),
    ("D??", None, None, None),
)


def _run(
    functions: tuple[CallbackFunction, ...], request: dict[str, object]
) -> list[list[tuple[str, object]]]:
    """Run `request` on a fresh in-memory `graph` table holding `ROWS`, with `functions`
    as the toy database's callback functions."""
    database = dataclasses.replace(TOY, callback_functions=functions)
    with contextlib.closing(sqlite3.connect(":memory:")) as connection:
        connection.execute(
            "CREATE TABLE graph (graph6 TEXT, n INTEGER, planar INTEGER, ds TEXT)"
        )
        connection.executemany("INSERT INTO graph VALUES (?, ?, ?, ?)", ROWS)
        register_callbacks(connection, database)
        is_safe_alias = safe_alias_predicate(connection, database)
        return run_query(connection, database, is_safe_alias, request)


def _output_of_each_graph(function: CallbackFunction) -> list[object]:
    """The value `function(g.n)` takes on each row, in `graph6` order."""
    rows = _run(
        (function,),
        {
            "domains": [["g", "Graph"]],
            "output": [["k", f"{function.name}(g.n)"]],
            "order": [["g.graph6", "asc"]],
        },
    )
    return [row[0][1] for row in rows]


def test_a_condition_calls_the_python_function() -> None:
    rows = _run(
        TOY.callback_functions,
        {
            "domains": [["g", "Graph"]],
            "output": [["graph6", "g.graph6"]],
            "condition": "double(g.n) > 4",
            "order": [["g.graph6", "asc"]],
        },
    )
    assert rows == [[("graph6", "Bw")], [("graph6", "C~")]]


def test_a_null_argument_gives_null_without_calling_the_function() -> None:
    seen: list[int] = []

    def record(n: int) -> int:
        seen.append(n)
        return n

    function = CallbackFunction("record", (IntType(),), IntType(), record)
    assert _output_of_each_graph(function) == [2, 3, 4, None]
    assert seen == [2, 3, 4]


def test_a_rejected_row_gives_null_for_that_row_only() -> None:
    def even_or_fail(n: int) -> int:
        if n % 2 == 1:
            raise MathQLError(f"{n} is odd")
        return n

    function = CallbackFunction("even_or_fail", (IntType(),), IntType(), even_or_fail)
    assert _output_of_each_graph(function) == [2, None, 4, None]


def test_a_result_of_the_wrong_type_stops_the_query() -> None:
    def text_instead_of_int(n: int) -> str:
        return "not an int"

    function = CallbackFunction("bad", (IntType(),), IntType(), text_instead_of_int)
    with pytest.raises(sqlite3.OperationalError):
        _output_of_each_graph(function)


def test_booleans_and_lists_cross_into_python_and_back() -> None:
    def negated(b: bool) -> bool:
        return not b

    def reversed_list(items: list[int]) -> list[int]:
        return items[::-1]

    functions = (
        CallbackFunction("negated", (BoolType(),), BoolType(), negated),
        CallbackFunction(
            "reversed", (ListType(IntType()),), ListType(IntType()), reversed_list
        ),
    )
    rows = _run(
        functions,
        {
            "domains": [["g", "Graph"]],
            "output": [["graph6", "g.graph6"], ["r", "reversed(g.ds)"]],
            "condition": "negated(g.planar)",
        },
    )
    assert rows == [[("graph6", "C~"), ("r", [1, 2, 3, 4])]]


def test_a_served_connection_can_call_the_callback_functions(tmp_path: Path) -> None:
    path = tmp_path / "toy.db"
    with contextlib.closing(sqlite3.connect(path)) as writer:
        writer.execute("CREATE TABLE graph (graph6 TEXT, n INTEGER, planar INTEGER, ds TEXT)")
        writer.commit()
    opened = databases._open(TOY, path)
    assert opened.connection.execute("SELECT mathql_double(21)").fetchone() == (42,)
    opened.connection.close()


def test_a_failed_open_closes_the_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "not_a_database.db"
    path.write_text("this is not a SQLite file")
    opened: list[sqlite3.Connection] = []

    def open_and_keep(path: Path) -> sqlite3.Connection:
        connection = open_read_only(path)
        opened.append(connection)
        return connection

    monkeypatch.setattr(databases, "open_read_only", open_and_keep)
    with pytest.raises(sqlite3.DatabaseError):
        databases._open(TOY, path)
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        opened[0].execute("SELECT 1")


def test_the_instructions_list_the_callback_functions() -> None:
    with_doc = CallbackFunction("double", (IntType(),), IntType(), double, doc="twice x")
    lines = _database_section(
        "toy", dataclasses.replace(TOY, callback_functions=(with_doc,)).describe()
    )
    functions_at = lines.index("### Functions, written `f(x, y)`")
    assert lines[functions_at + 1] == "- double(int) : int — twice x"
    assert functions_at < lines.index("### Examples (call `describe` for the full list)")


def test_the_instructions_list_the_postprocess_functions() -> None:
    lines = _database_section("toy", TOY.describe())
    post_at = lines.index("### Postprocess functions, written `f(x, y)` in `postprocess` only")
    assert lines[post_at + 1] == "- plus(int, int) : int — a + b"
    assert lines.count("- plus(int, int) : int — a + b") == 1


def test_the_instructions_have_no_postprocess_section_without_post_functions() -> None:
    lines = _database_section("toy", dataclasses.replace(TOY, post_functions=()).describe())
    assert "### Postprocess functions, written `f(x, y)` in `postprocess` only" not in lines


def test_the_instructions_have_no_functions_section_without_functions() -> None:
    lines = _database_section(
        "toy", dataclasses.replace(TOY, callback_functions=()).describe()
    )
    assert "### Functions, written `f(x, y)`" not in lines
