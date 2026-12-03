"""The toy database the type-checking, compilation, and postprocess suites share."""

from bridge_mcp.mathql.database import (
    CallbackFunction,
    Column,
    Database,
    ForeignKey,
    PostFunction,
    Schema,
    SqlFunction,
)
from bridge_mcp.mathql.types import BoolType, IntType, ListType, StringType

GRAPH = Schema(
    table="graph",
    columns={
        "graph6": Column("graph6", StringType(), True, ""),
        "n": Column("n", IntType(), False, ""),
        "planar": Column("planar", BoolType(), False, ""),
        "ds": Column("ds", ListType(IntType()), False, ""),
    },
    foreign_keys={},
    doc="",
)

MANIPLEX = Schema(
    table="maniplex",
    columns={
        "mid": Column("mid", IntType(), True, ""),
        "size": Column("size", IntType(), False, ""),
    },
    foreign_keys={"skeleton": ForeignKey("Graph", (("skeleton_graph6", "graph6"),), "")},
    doc="",
)


def plus(a: int, b: int) -> int:
    return a + b


def double(x: int) -> int:
    return 2 * x


DATABASE = Database(
    overview="toy",
    constants=(),
    domains={"Graph": GRAPH, "Maniplex": MANIPLEX},
    examples=(),
    sql_functions=(SqlFunction("size", (StringType(),), IntType(), "length"),),
    post_functions=(
        PostFunction("plus", (IntType(), IntType()), IntType(), plus, doc="a + b"),
    ),
    callback_functions=(CallbackFunction("double", (IntType(),), IntType(), double),),
)
