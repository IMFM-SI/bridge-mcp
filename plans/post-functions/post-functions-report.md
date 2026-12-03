# Report: post functions (branch `callback-functions`)

## Summary

A **post function** (`PostFunction`) is a Python function a MathQL query can call in
`postprocess`, after SQLite has returned the rows. This change:

- gives `PostFunction` a `doc` field, the same as `CallbackFunction`,
- shows post functions and their docs to the client (`describe` tool and server
  instructions),
- adds the first real post function, `degree_sum`, to the `math_data` database,
- removes one piece of double documentation.

Before, the only post function was `plus` in the test database `tests/toy.py`, and a
client had no way to find out which functions `postprocess` accepts.

Example query that uses `degree_sum`:

```json
{
  "domains": [["g", "Graph"]],
  "output": [["degree_sequence", "g.degree_sequence"], ["num_edges", "g.num_edges"]],
  "condition": "g.num_vertices == 3",
  "postprocess": [["degree_sum", "degree_sum(degree_sequence)"]]
}
```

It returns the four graphs on 3 vertices. The degree sum is always twice the number of
edges (the handshake lemma):

```
[0, 0, 0]  edges 0  → degree_sum 0
[1, 1, 0]  edges 1  → degree_sum 2
[2, 1, 1]  edges 2  → degree_sum 4
[2, 2, 2]  edges 3  → degree_sum 6
```

## Post functions and callback functions

| | Callback function | Post function |
|---|---|---|
| Where a query writes it | `condition`, `output`, `order` | `postprocess` only |
| Who calls it | SQLite, while it reads the rows | Python, after SQLite returns the rows |
| Arguments | fields of the domains | output columns and earlier `postprocess` entries |
| Python signature | one parameter per argument, e.g. `_non_edges(n, m)` | one `Sequence` of all arguments, e.g. `_degree_sum(args)` |
| Listed in `describe` under | `"functions"` | `"postFunctions"` |

A `postprocess` entry can only use output columns, so a value a post function needs
must be in `output` first. The example above outputs `g.degree_sequence` for this reason.

## How a call flows

1. **Type check**: `degree_sum` is looked up among the database's post functions
   (`Database.post_context`), so a wrong argument type or count is rejected before
   anything runs.
2. **Compile**: nothing. `postprocess` leaves no trace in the SQL statement.
3. **Run**: for each returned row, `eval_postprocess` in `execute.py` decodes the
   output cells into Python values (a `list int` column becomes a Python `list`) and
   calls the function's `implementation` with the list of argument values.

## Behaviour of a post function at run time

- If the function raises any exception, the error is caught and that entry gets the
  value `null` for that row. The rest of the row and the rest of the query continue.
- `degree_sum` raises `MathQLError` when it gets anything other than a list of
  integers (booleans count as not integers).

## Where the documentation shows

Each function's description is written once, in its `doc=` argument. Two readers use
it, both through `Database.describe()`:

- The **`describe` tool** returns it in JSON:
  ```json
  "postFunctions": [{"name": "degree_sum", "arguments": ["list int"], "result": "int",
                     "doc": "the sum of a list of integers, e.g. of a degree sequence (twice the edges)"}]
  ```
- The **server instructions** build their text from `describe()`. For a database
  with post functions they get a section:
  ```
  ### Postprocess functions, written `f(x, y)` in `postprocess` only
  - degree_sum(list int) : int — the sum of a list of integers, e.g. of a degree sequence (twice the edges)
  ```
  The section is left out when a database has no post functions.

## Double documentation

| Place | Finding | Action |
|---|---|---|
| `describe` tool and server instructions | Same text in both, but from one source (`describe()`) | None needed |
| `_non_edges` in `functions.py` | Its docstring repeated its `doc=` | Docstring removed; `doc=` is the only description |
| Function lists in `describe()` | A function declared twice would show twice | Duplicate check extended to post functions |
| Code that builds the lists | Same dict and line code for both kinds | Shared helpers `_describe_function` and `_function_lines` |

## Function names

`Database.__post_init__` now checks names in two separate groups:

- **query functions** (`SqlFunction` and `CallbackFunction`) must have different names,
- **post functions** must have different names.

A post function **may** share a name with a callback function, because the two are
written in different parts of a query and never meet. For example, a post function
`double` and a callback function `double` are both allowed.

## Changed files

| File | Change |
|---|---|
| `src/bridge_mcp/mathql/database.py` | `PostFunction.doc`; `"postFunctions"` in `describe()`; helpers `_reject_duplicate_names` and `_describe_function` |
| `src/bridge_mcp/mathql/tools.py` | Postprocess section in the instructions; helper `_function_lines`; `describe` tool docstring |
| `src/bridge_mcp/mathql/databases/functions.py` | New `DEGREE_SUM`; `_non_edges` docstring removed |
| `src/bridge_mcp/mathql/databases/math_data.py` | Registers `DEGREE_SUM`; new example query |

## Tests

| File | What it checks |
|---|---|
| `tests/test_functions.py` | `degree_sum` on four small lists; it rejects a number, a list of text, and a list of booleans. |
| `tests/test_database.py` | `describe()` lists `degree_sum` under `"postFunctions"` and not under `"functions"`; a post function declared twice raises `ValueError`; a post function may share a name with a callback function. |
| `tests/test_callback.py` | The instructions show the postprocess section with `plus` exactly once, and leave the section out when there are no post functions. |
| `tests/test_execute.py` | End-to-end on the real database: all 11 graphs on 4 vertices have `degree_sum == 2 · edges`. |
| `tests/toy.py` | The toy function `plus` gets `doc="a + b"`. |

## Verification

| Check | Result |
|---|---|
| `pytest` | 272 passed, 4 skipped, 1 failed |
| `mypy src` | passes |
| `ruff check .` | 30 errors |
| `ruff format --check .` | 1 file would be reformatted |

None of these failures comes from this change:

- The failing test `test_server.py::test_a_malformed_graph6_string_carries_its_message`
  also fails on `main`.
- `ruff check .` finds 30 errors with and without this change.
- The formatter flags `HANDOFF.md`, which this change does not touch. All changed files
  are formatted.
- The 4 skipped tests need `sym-ob-small.db`, which is not present.

Manual check: the new example query returns the four graphs on 3 vertices with
`degree_sum` equal to twice `num_edges`, and the server instructions list
`degree_sum(list int) : int` once.

## Open points

- `SqlFunction` has no `doc` field and is not listed by `describe()`, so a client
  cannot see SQL functions such as the toy `size`. No real database declares one yet.
- The example query is in `describe`, but the instructions show only the first two
  examples, so the instructions don't include it.
- `Constant` has no `doc` field either.
