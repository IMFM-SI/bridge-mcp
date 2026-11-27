"""Python functions a query can call while SQLite reads the rows."""

from bridge_mcp.mathql.database import CallbackFunction
from bridge_mcp.mathql.types import IntType


def _non_edges(n: int, m: int) -> int:
    """How many edges a graph on `n` vertices with `m` edges lacks to be complete."""
    return n * (n - 1) // 2 - m


NON_EDGES = CallbackFunction(
    "non_edges",
    (IntType(), IntType()),
    IntType(),
    _non_edges,
    doc="the number of edges a graph on n vertices with m edges lacks to be complete",
)
