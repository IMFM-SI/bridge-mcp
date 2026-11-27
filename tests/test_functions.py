"""Checks for the callback functions in `bridge_mcp.mathql.databases.functions`."""

import pytest

from bridge_mcp.mathql.databases.functions import NON_EDGES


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
