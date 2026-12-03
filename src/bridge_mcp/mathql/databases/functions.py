"""Python functions a query can call: callback functions while SQLite reads the rows, and
postprocess functions after it has returned them."""

from collections.abc import Sequence

from bridge_mcp.mathql.database import CallbackFunction, PostFunction
from bridge_mcp.mathql.errors import MathQLError
from bridge_mcp.mathql.types import IntType, ListType


def _non_edges(n: int, m: int) -> int:
    return n * (n - 1) // 2 - m


NON_EDGES = CallbackFunction(
    "non_edges",
    (IntType(), IntType()),
    IntType(),
    _non_edges,
    doc="the number of edges a graph on n vertices with m edges lacks to be complete",
)


def _degree_sum(args: Sequence[object]) -> object:
    match args:
        case [list() as numbers] if all(type(x) is int for x in numbers):
            return sum(numbers)
        case _:
            raise MathQLError("degree_sum expects a list of integers")


DEGREE_SUM = PostFunction(
    "degree_sum",
    (ListType(IntType()),),
    IntType(),
    _degree_sum,
    doc="the sum of a list of integers, e.g. of a degree sequence (twice the edges)",
)
