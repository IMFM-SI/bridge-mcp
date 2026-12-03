"""The database: how domains, their fields, and the constants map to SQLite."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from bridge_mcp.mathql import sql
from bridge_mcp.mathql.context import (
    Context,
    DomainTy,
    Entry,
    InputField,
    Signature,
    TypeEntry,
)
from bridge_mcp.mathql.errors import MathQLError
from bridge_mcp.mathql.types import Ty
from bridge_mcp.mathql.types import render as render_type


@dataclass(frozen=True)
class Column:
    """A scalar field: the backing column, its type, whether it is part of the primary
    key, and a human description."""

    column: str
    ty: Ty
    is_primary: bool
    doc: str


@dataclass(frozen=True)
class ForeignKey:
    """A domain-valued field: the domain it links to, the matching column pairs
    (this table's column, the foreign table's column), and a human description."""

    domain: str
    columns: tuple[tuple[str, str], ...]
    doc: str


@dataclass(frozen=True)
class Schema:
    """A domain's realization: the table, the scalar fields and foreign keys each keyed
    by label, and a human description."""

    table: str
    columns: Mapping[str, Column]
    foreign_keys: Mapping[str, ForeignKey]
    doc: str

    def primary_columns(self) -> tuple[str, ...]:
        return tuple(c.column for c in self.columns.values() if c.is_primary)

    def get_foreign_key(self, label: str) -> ForeignKey:
        match self.foreign_keys.get(label):
            case None:
                raise MathQLError(f"unknown foreign key {label}")
            case foreign_key:
                return foreign_key


@dataclass(frozen=True)
class Constant:
    name: str
    ty: Ty
    sql: sql.Expr


@dataclass(frozen=True)
class SqlFunction:
    """A function callable in the condition, the output, and the order: its MathQL name,
    its signature, and the SQL function it compiles to."""

    name: str
    arg_types: tuple[Ty, ...]
    result_ty: Ty
    sql_name: str

    def signature(self) -> Signature:
        return Signature(self.arg_types, self.result_ty)


@dataclass(frozen=True)
class PostFunction:
    """A function callable in the postprocess clause: its MathQL name, its signature, an
    implementation over the decoded argument values, raising `MathQLError` on an
    argument it rejects, and a human description."""

    name: str
    arg_types: tuple[Ty, ...]
    result_ty: Ty
    implementation: Callable[[Sequence[object]], object]
    doc: str = ""

    def signature(self) -> Signature:
        return Signature(self.arg_types, self.result_ty)


@dataclass(frozen=True)
class CallbackFunction:
    """A Python function a query can call while SQLite reads the rows: its MathQL name,
    its signature, an implementation over the decoded argument values, and a human
    description. SQLite knows it as `mathql_` followed by its name."""

    name: str
    arg_types: tuple[Ty, ...]
    result_ty: Ty
    implementation: Callable[..., object]
    doc: str = ""

    @property
    def sql_name(self) -> str:
        return f"mathql_{self.name}"

    def signature(self) -> Signature:
        return Signature(self.arg_types, self.result_ty)


@dataclass(frozen=True)
class Example:
    note: str
    query: Mapping[str, object]


def _reject_duplicate_names(
    functions: Sequence[SqlFunction | PostFunction | CallbackFunction],
) -> None:
    names = [f.name for f in functions]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValueError(f"functions declared twice: {', '.join(duplicates)}")


def _describe_function(f: PostFunction | CallbackFunction) -> dict[str, object]:
    """A documented function as JSON."""
    return {
        "name": f.name,
        "arguments": [render_type(t) for t in f.arg_types],
        "result": render_type(f.result_ty),
        "doc": f.doc,
    }


@dataclass(frozen=True)
class Database:
    overview: str
    constants: tuple[Constant, ...]
    domains: Mapping[str, Schema]
    examples: tuple[Example, ...]
    sql_functions: tuple[SqlFunction, ...] = ()
    post_functions: tuple[PostFunction, ...] = ()
    callback_functions: tuple[CallbackFunction, ...] = ()

    def __post_init__(self) -> None:
        _reject_duplicate_names(self.query_functions())
        _reject_duplicate_names(self.post_functions)

    def query_functions(self) -> tuple[SqlFunction | CallbackFunction, ...]:
        """The functions callable in the condition, the output, and the order."""
        return (*self.sql_functions, *self.callback_functions)

    def domain_context(self) -> dict[str, DomainTy]:
        return {
            name: DomainTy(
                input_fields={
                    label: InputField(c.ty, c.is_primary)
                    for label, c in schema.columns.items()
                },
                domain_fields={label: fk.domain for label, fk in schema.foreign_keys.items()},
            )
            for name, schema in self.domains.items()
        }

    def sql_context(self) -> Context:
        """The context of the condition, the output, and the order."""
        idents: dict[str, Entry] = {c.name: TypeEntry(c.ty) for c in self.constants}
        return Context(
            domains=self.domain_context(),
            idents=idents,
            functions={f.name: f.signature() for f in self.query_functions()},
        )

    def post_context(self) -> Context:
        """The context of the postprocess clause: the postprocess functions."""
        return Context(
            domains={},
            idents={},
            functions={f.name: f.signature() for f in self.post_functions},
        )

    def describe(self) -> dict[str, object]:
        """The schema as JSON."""
        return {
            "overview": self.overview,
            "domains": [
                {
                    "name": name,
                    "doc": schema.doc,
                    "inputFields": [
                        {"label": label, "type": render_type(c.ty), "doc": c.doc}
                        for label, c in schema.columns.items()
                    ],
                    "domainFields": [
                        {"label": label, "domain": fk.domain, "doc": fk.doc}
                        for label, fk in schema.foreign_keys.items()
                    ],
                }
                for name, schema in self.domains.items()
            ],
            "constants": [{"name": c.name, "type": render_type(c.ty)} for c in self.constants],
            "functions": [_describe_function(f) for f in self.callback_functions],
            "postFunctions": [_describe_function(f) for f in self.post_functions],
            "examples": [{"note": e.note, "query": e.query} for e in self.examples],
        }
