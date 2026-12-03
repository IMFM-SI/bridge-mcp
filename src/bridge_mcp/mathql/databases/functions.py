"""Python functions a query can call: callback functions while SQLite reads the rows, and
postprocess functions after it has returned them."""

from bridge_mcp.mathql.database import CallbackFunction, PostFunction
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


def _degree_sum(numbers: list[int]) -> int:
    return sum(numbers)


DEGREE_SUM = PostFunction(
    "degree_sum",
    (ListType(IntType()),),
    IntType(),
    _degree_sum,
    doc="the sum of a list of integers, e.g. of a degree sequence (twice the edges)",
)
