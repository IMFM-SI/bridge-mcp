"""Checks for the math_data database: SQL rendering and the schema description."""

import dataclasses
from typing import Any

import pytest

from bridge_mcp.mathql.database import CallbackFunction, PostFunction, SqlFunction
from bridge_mcp.mathql.databases.math_data import database
from bridge_mcp.mathql.execute import compiled_sql_query
from bridge_mcp.mathql.types import IntType, StringType
from tests.aliases import safe_alias

_safe_alias = safe_alias(database)


def _rendered(request: dict[str, Any]) -> str:
    return compiled_sql_query(database, _safe_alias, request)


def test_render_simple() -> None:
    rendered = _rendered(
        {
            "domains": [["g", "Graph"]],
            "output": [["graph6", "g.graph6"]],
            "condition": "g.num_vertices == 5",
        }
    )
    assert rendered == (
        'SELECT c1."graph6" AS c2 FROM "graph" AS c1 WHERE (c1."num_vertices" = 5)'
    )


def test_render_order_and_limit() -> None:
    rendered = _rendered(
        {
            "domains": [["g", "Graph"]],
            "output": [["graph6", "g.graph6"]],
            "condition": "g.num_vertices == 5",
            "order": [["g.num_edges", "desc"]],
            "limit": 3,
        }
    )
    assert rendered.endswith(
        'WHERE (c1."num_vertices" = 5) ORDER BY c1."num_edges" DESC LIMIT 3'
    )


def test_render_list_literal() -> None:
    rendered = _rendered(
        {
            "domains": [["g", "Graph"]],
            "output": [["graph6", "g.graph6"]],
            "condition": "g.degree_sequence == [2, 2, 2]",
        }
    )
    assert '(json(c1."degree_sequence") = json(json_array(2, 2, 2)))' in rendered


def test_id_is_graph6() -> None:
    rendered = _rendered({"domains": [["g", "Graph"]], "output": [["gid", "id(g)"]]})
    assert rendered == 'SELECT c1."graph6" AS c2 FROM "graph" AS c1 WHERE 1'


def test_describe() -> None:
    described: Any = database.describe()
    assert described["overview"].startswith("Three collections")
    domains = described["domains"]
    assert domains[0]["name"] == "Graph"
    fields = {f["label"]: f["type"] for f in domains[0]["inputFields"]}
    assert fields["graph6"] == "string"
    assert fields["degree_sequence"] == "list int"
    links = {f["label"]: f["domain"] for f in domains[0]["domainFields"]}
    assert links == {"source": "Source", "automorphism_group": "Group"}
    assert all("output" in e["query"] for e in described["examples"])


def _double(x: int) -> int:
    return 2 * x


DOUBLE = CallbackFunction("double", (IntType(),), IntType(), _double, doc="twice x")


def test_callback_sql_name_has_prefix() -> None:
    assert DOUBLE.sql_name == "mathql_double"


def test_describe_lists_callback_functions() -> None:
    described: Any = dataclasses.replace(database, callback_functions=(DOUBLE,)).describe()
    assert described["functions"] == [
        {"name": "double", "arguments": ["int"], "result": "int", "doc": "twice x"}
    ]


def test_describe_lists_the_post_functions_apart() -> None:
    described: Any = database.describe()
    assert described["postFunctions"] == [
        {
            "name": "degree_sum",
            "arguments": ["list int"],
            "result": "int",
            "doc": "the sum of a list of integers, e.g. of a degree sequence (twice the edges)",
        }
    ]
    assert "degree_sum" not in [f["name"] for f in described["functions"]]


def test_a_post_function_declared_twice_is_rejected() -> None:
    twice = (*database.post_functions, *database.post_functions)
    with pytest.raises(ValueError, match="functions declared twice: degree_sum"):
        dataclasses.replace(database, post_functions=twice)


def test_a_post_function_may_share_a_name_with_a_callback_function() -> None:
    post_double = PostFunction("double", (IntType(),), IntType(), lambda args: args[0])
    dataclasses.replace(database, post_functions=(post_double,), callback_functions=(DOUBLE,))


def test_a_function_declared_twice_is_rejected() -> None:
    sql_double = SqlFunction("double", (StringType(),), IntType(), "length")
    with pytest.raises(ValueError, match="functions declared twice: double"):
        dataclasses.replace(
            database, sql_functions=(sql_double,), callback_functions=(DOUBLE,)
        )
