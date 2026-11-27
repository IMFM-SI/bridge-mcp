"""Type-checking guards, ported from the Lean Test.lean."""

import pytest

from bridge_mcp.mathql import input as ast
from bridge_mcp.mathql.context import Context
from bridge_mcp.mathql.errors import MathQLError
from bridge_mcp.mathql.operators import Direction
from bridge_mcp.mathql.parser import parse_expression
from bridge_mcp.mathql.typecheck import check_query, infer
from bridge_mcp.mathql.types import BoolType, IntType, StringType
from tests.toy import DATABASE as TOY

CONTEXT: Context = TOY.sql_context()


def _query(
    output: list[tuple[str, str]],
    condition: str,
    order: list[tuple[str, Direction]] | None = None,
) -> ast.Query:
    return ast.Query(
        domains=(ast.Binding("g", "Graph"), ast.Binding("h", "Graph")),
        output=tuple((name, parse_expression(e)) for name, e in output),
        condition=parse_expression(condition),
        order=(
            tuple(ast.OrderEntry(parse_expression(e), d) for e, d in order)
            if order is not None
            else None
        ),
    )


def _elaborates(
    output: list[tuple[str, str]],
    condition: str,
    order: list[tuple[str, Direction]] | None = None,
) -> bool:
    try:
        check_query(TOY, _query(output, condition, order))
    except MathQLError:
        return False
    return True


def test_well_typed() -> None:
    assert _elaborates([("n", "g.n")], "g.planar")
    assert _elaborates([("n", "g.n")], "g.n > 3")
    assert _elaborates([("a", "g.n"), ("b", "g.n")], "true")
    assert _elaborates([("a", "g.n"), ("b", "h.n")], "g.n = h.n")
    assert _elaborates([("n", "g.n")], "defined g.n")
    assert _elaborates([("n", "g.n")], "undefined g.planar || g.n > 0")


def test_id_and_obj() -> None:
    assert _elaborates([("gid", "id(g)")], "id(g) == 'abc'")
    assert _elaborates([("m", "Graph['abc'].n")], "Graph['abc'].n > 3")
    assert not _elaborates([("n", "g.n")], "id(g) == 3")  # id is string, not int
    assert not _elaborates([("g", "g")], "true")  # a bare object is not an expression
    assert not _elaborates([("n", "g.n")], "Graph[].n > 3")  # wrong number of key parts


def test_ill_typed() -> None:
    assert not _elaborates([("n", "g.n")], "g.n")  # condition is int, not bool
    assert not _elaborates([("b", "g.bogus")], "g.planar")  # unknown field
    assert not _elaborates([("n", "g.n")], "g.planar + 1")  # bool in arithmetic
    assert not _elaborates([("n", "g.n")], "g.n / g.planar")  # bool in arithmetic


def test_outputs_are_independent() -> None:
    assert not _elaborates([("m", "g.n"), ("k", "m + 1")], "true")


def test_order_sees_output_aliases() -> None:
    assert _elaborates([("m", "g.n * g.n")], "g.planar", [("m", Direction.DESC)])
    assert _elaborates([("m", "g.n")], "true", [("m + 1", Direction.ASC)])
    assert _elaborates([("id", "g.n")], "true", [("id", Direction.DESC)])  # id is ordinary
    assert not _elaborates([("m", "g.n")], "m > 0")  # but the condition does not


def test_domain_fields() -> None:
    ctx = CONTEXT.extend_domain_ident("m", "Maniplex")
    int_ty, _ = infer(ctx, parse_expression("m.skeleton.n"))
    assert int_ty == IntType()
    string_ty, _ = infer(ctx, parse_expression("id(m.skeleton)"))
    assert string_ty == StringType()
    with pytest.raises(MathQLError):
        infer(ctx, parse_expression("m.skeleton"))  # a bare object


def test_lists_and_tuples() -> None:
    assert _elaborates([("n", "g.n")], "[g.n, g.n] == [1, 2]")
    assert _elaborates([("n", "g.n")], "(g.n, g.planar) == (1, true)")
    assert _elaborates([("n", "g.n")], "(g.n, g.planar).0 == g.n")
    assert not _elaborates([("n", "g.n")], "(g.n, g.planar) == (g.n, g.n)")  # types differ


def test_infer_directly() -> None:
    ctx = CONTEXT.extend_domain_ident("g", "Graph")
    int_ty, _ = infer(ctx, parse_expression("g.n + 1"))
    assert int_ty == IntType()
    bool_ty, _ = infer(ctx, parse_expression("g.planar && g.n > 0"))
    assert bool_ty == BoolType()


def test_function_calls() -> None:
    assert _elaborates([("n", "g.n")], "size(g.graph6) > 2")
    assert _elaborates([("k", "size(g.graph6)")], "size(g.graph6) > size('ab')")
    assert not _elaborates([("n", "g.n")], "size(g.n) > 2")  # the argument is an int
    assert not _elaborates([("n", "g.n")], "size() > 2")  # too few arguments
    assert not _elaborates([("n", "g.n")], "size('a', 'b') > 2")  # too many
    assert not _elaborates([("n", "foo(3)")], "true")  # foo is in no function table
    assert not _elaborates([("n", "g.n")], "size(g.graph6)")  # a condition is checked at bool


def test_callback_function_calls() -> None:
    assert _elaborates([("n", "g.n")], "double(g.n) > 2")
    assert _elaborates([("k", "double(g.n)")], "double(double(g.n)) > g.n")
    assert not _elaborates([("n", "g.n")], "double(g.graph6) > 2")  # the argument is a string
    assert not _elaborates([("n", "g.n")], "double(g.n, g.n) > 2")  # too many arguments
    assert not _elaborates([("n", "g.n")], "double(g.n)")  # a condition is checked at bool


def test_a_call_denotes_no_object() -> None:
    ctx = CONTEXT.extend_domain_ident("g", "Graph")
    with pytest.raises(MathQLError):
        infer(ctx, parse_expression("size(g.graph6).n"))


def _post_elaborates(output: list[tuple[str, str]], post: list[tuple[str, str]]) -> bool:
    """Does a query with the given output and postprocess entries type-check?"""
    source = ast.Query(
        domains=(ast.Binding("g", "Graph"), ast.Binding("h", "Graph")),
        output=tuple((name, parse_expression(e)) for name, e in output),
        condition=ast.BoolLit(True),
        postprocess=tuple((name, parse_expression(e)) for name, e in post),
    )
    try:
        check_query(TOY, source)
    except MathQLError:
        return False
    return True


def test_postprocess_well_formed() -> None:
    assert _post_elaborates([("n", "g.n")], [("k", "3")])
    assert _post_elaborates([("n", "g.n")], [("k", "n")])
    assert _post_elaborates([("n", "g.n")], [("k", "plus(n, 1)")])
    assert _post_elaborates([("n", "g.n")], [])


def test_postprocess_is_scoped_in_order() -> None:
    assert _post_elaborates([("n", "g.n")], [("k", "plus(n, 1)"), ("m", "plus(k, 2)")])
    assert not _post_elaborates([("n", "g.n")], [("k", "plus(m, 1)"), ("m", "n")])


def test_postprocess_names_are_fresh() -> None:
    assert not _post_elaborates([("n", "g.n")], [("n", "3")])  # shadows an output column
    assert not _post_elaborates([("n", "g.n")], [("k", "3"), ("k", "4")])  # rebinds an entry


def test_postprocess_checks_calls() -> None:
    assert not _post_elaborates([("n", "g.n")], [("k", "plus(1)")])
    assert not _post_elaborates([("n", "g.n")], [("k", "plus(1, 2, 3)")])
    assert not _post_elaborates([("s", "id(g)")], [("k", "plus(s, 1)")])  # s is a string
    assert not _post_elaborates([("n", "g.n")], [("k", "bogus(1, 2)")])
    assert not _post_elaborates([("n", "g.n")], [("k", "plus(zzz, 1)")])


def test_the_two_function_tables_are_separate() -> None:
    assert not _elaborates([("n", "g.n")], "plus(g.n, 1) > 3")  # plus runs after SQL
    assert not _post_elaborates([("s", "id(g)")], [("k", "size(s)")])  # size compiles to SQL


def test_postprocess_sees_no_domain_variables() -> None:
    assert not _post_elaborates([("n", "g.n")], [("k", "g.n")])


def test_output_column_names_are_distinct() -> None:
    assert _elaborates([("a", "g.n"), ("b", "h.n")], "true")
    assert _elaborates([("g", "g.n"), ("h", "h.n")], "true")  # a variable's name is free
    assert not _elaborates([("n", "g.n"), ("n", "h.n")], "true")


def test_domain_variables_are_distinct() -> None:
    def elaborates(domains: list[tuple[str, str]]) -> bool:
        source = ast.Query(
            domains=tuple(ast.Binding(var, domain) for var, domain in domains),
            output=(("n", parse_expression("g.n")),),
            condition=ast.BoolLit(True),
        )
        try:
            check_query(TOY, source)
        except MathQLError:
            return False
        return True

    assert elaborates([("g", "Graph"), ("h", "Graph")])
    assert not elaborates([("g", "Graph"), ("g", "Graph")])
    assert not elaborates([("g", "Graph"), ("g", "Maniplex")])
