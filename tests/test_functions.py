"""Checks for the functions in `bridge_mcp.mathql.databases.functions`."""

import pytest

from bridge_mcp.mathql import expr
from bridge_mcp.mathql.databases.functions import DEGREE_SUM, NON_EDGES
from bridge_mcp.mathql.errors import MathQLError
from bridge_mcp.mathql.execute import PostEnvironment, eval_post_expr


@pytest.mark.parametrize(
    ("n", "m", "missing"),
    (
        (1, 0, 0),  # a single vertex is complete
        (3, 3, 0),  # the triangle is complete
        (3, 2, 1),  # the path on three vertices lacks one edge
        (4, 0, 6),  # four vertices and no edges lack all six
    ),
)
def test_non_edges(n: int, m: int, missing: int) -> None:
    assert NON_EDGES.implementation(n, m) == missing


@pytest.mark.parametrize(
    ("degrees", "total"),
    (
        ([], 0),  # the empty graph has no degrees
        ([0], 0),  # a single vertex has degree zero
        ([2, 2, 2], 6),  # the triangle: three edges, degree sum six
        ([2, 1, 1], 4),  # the path on three vertices: two edges, degree sum four
    ),
)
def test_degree_sum(degrees: list[int], total: int) -> None:
    assert DEGREE_SUM.implementation(degrees) == total


def _call_degree_sum(argument: object) -> object:
    """`degree_sum(d)` evaluated in postprocess with `d` bound to `argument`."""
    env = PostEnvironment({"d": argument}, {"degree_sum": DEGREE_SUM})
    return eval_post_expr(env, expr.Call("degree_sum", (expr.Ident("d"),)))


def test_postprocess_calls_degree_sum_on_a_list_of_integers() -> None:
    assert _call_degree_sum([2, 1, 1]) == 4


@pytest.mark.parametrize("argument", (3, ["a"], [True]))
def test_postprocess_rejects_anything_but_a_list_of_integers(argument: object) -> None:
    with pytest.raises(MathQLError, match="degree_sum expects list int"):
        _call_degree_sum(argument)


def test_an_absent_argument_gives_an_absent_degree_sum() -> None:
    assert _call_degree_sum(None) is None
