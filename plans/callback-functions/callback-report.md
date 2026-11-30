# Report: callback functions (branch `callback-functions`)

## Summary

A MathQL query can now call selected **Python** functions inside `condition`, `output`
and `order`, while SQLite reads the rows. Before, only native SQL functions
(`SqlFunction`) worked there, and Python functions (`PostFunction`) ran only in
`postprocess`, after SQLite had returned the rows.

Example query that uses the first callback function, `non_edges`:

```json
{
  "domains": [["g", "Graph"]],
  "output": [["graph6", "g.graph6"], ["n", "g.num_vertices"]],
  "condition": "non_edges(g.num_vertices, g.num_edges) == 0"
}
```

It returns the complete graphs that have 1 to 8 vertices.

## How a call flows

1. **Type check**: `non_edges` is looked up among the database's query functions, so a
   wrong argument type or count is rejected before anything runs.
2. **Compile**: `non_edges(...)` becomes the SQL call `mathql_non_edges(...)`.
3. **Run**: SQLite calls the Python function that was registered on the connection under
   the name `mathql_non_edges`.


## Behaviour of a callback function at run time

- A NULL argument gives NULL; the Python function is not called.
- If the function raises `MathQLError`, `ValueError` or `ArithmeticError`, that row
  gets NULL and the rest of the query continues.
- If the function returns a value of the wrong type, the query stops with
  `sqlite3.OperationalError`. This means a bug in our own Python code.

## Security

No new code was needed. A client cannot add a function of its own:

- SQL has no statement that creates a function, and extension loading is turned off.
- The `sql` tool accepts only `SELECT` statements.
- The `query` tool accepts only functions the `Database` declares.

The `sql` tool **can** call `mathql_non_edges` directly, with unchecked arguments. Bad
arguments are reported as a normal tool error, and there is a test for this. Every callback
function must therefore only compute a value from its arguments: no files, network or
database writes.

## Function names and the `mathql_` prefix

Each callback function has two names: its **MathQL name**, which a query writes (e.g.
`non_edges`), and its **SQL name**, which SQLite knows (`mathql_non_edges`). Two different
guards stop name clashes.

**The duplicate check** in `Database.__post_init__` compares the MathQL names of the
functions declared in the `Database`. If an SQL function (SQLFunction) and a callback function are both
called `non_edges`, the database does not build:

```
ValueError: functions declared twice: non_edges
```

**The `mathql_` prefix** protects SQLite's built-in functions (`length`, `abs`, `max`,
`lower`, `json_extract`, ...). The `Database` does not declare most of them, so the
duplicate check cannot see them. `create_function` silently replaces a built-in that has
the same name and the same number of arguments:

```
built-in length("abc") = 3
after registering a Python length: 99
```

Without the prefix, a callback function called `length` would pass the duplicate check
and replace SQLite's `length` on the connection. Then the toy database's `size(...)`,
which compiles to SQL `length(...)`, would run the Python function, and so would any
`SELECT length(...)` sent through the `sql` tool. Nothing would report an error; only the
results would be wrong. With the prefix, the SQL name is `mathql_length`. No SQLite
built-in starts with `mathql_`, so a callback function can never replace one.

In short our callback functions override the function names that the user would call, but do not override acctual functions.

<!-- | Mistake | Caught by |
|---|---|
| A callback function with the same MathQL name as a declared SQL function | the duplicate check (the database does not build) |
| A callback function with the same name as a SQLite built-in | the `mathql_` prefix |
| An SQL function whose SQL name is set to `mathql_...` by hand | nothing yet (see Open points) | -->

## Tests

| File | What it checks |
|---|---|
| `tests/test_callback.py` (new) | A condition calls the function; a NULL argument skips the call; a rejected row gives NULL for that row only; a wrong result type stops the query; booleans and lists convert both ways; served connections have the functions; a failed open closes the connection; the instructions list the functions only when there are some. |
| `tests/test_functions.py` (new) | `non_edges` on four small cases. |
| `tests/test_compile.py` | `double(g.n)` compiles to `mathql_double(...)`. |
| `tests/test_typecheck.py` | Wrong argument type, wrong argument count, and a non-boolean condition are rejected. |
| `tests/test_database.py` | SQL name prefix; `describe()` lists functions; a duplicate name raises `ValueError`. |
| `tests/test_execute.py` | End-to-end on the real database: `non_edges == 0` returns exactly the complete graphs. |
| `tests/test_sql_tool.py` | `mathql_non_edges` works through the `sql` tool; text arguments give a tool error. |
| `tests/toy.py`, `test_wellformed_sql.py` | The toy database gets a `double` function. The test fixtures open connections with `databases._open`, so they have the callback functions registered. |


## Verification

| Check | Result |
|---|---|
| `pytest` | 259 passed, 4 skipped, 1 failed |
| `mypy src` | passes |
| `ruff check .` | 30 errors |
| `ruff format --check .` | 2 files would be reformatted |

None of these failures comes from this branch's code:

- The failing test `test_server.py::test_a_malformed_graph6_string_carries_its_message`
  also fails on `main`.
- `main` has the same 30 lint errors.
- The formatter flags `HANDOFF.md` (already on `main`) and `plans/callback.md` (a notes
  file, not code).
- The 4 skipped tests need `sym-ob-small.db`, which is not present.

Manual check through the server's tools: `describe` lists `non_edges(int, int) : int`,
the instructions mention it, and the example query returns only complete graphs.

## Open points

- An `SqlFunction` whose SQL name is `mathql_non_edges` but whose MathQL name is different
  (e.g. `missing`) is accepted without an error. After `register_callbacks`, both
  `missing(...)` and `non_edges(...)` run the Python function. A fix:
  `Database.__post_init__` could reject an `SqlFunction` whose SQL name starts with
  `mathql_`.
- No test converts a **string** to SQLite's format and back again (int, bool and list
  conversions are covered).
- Out of scope: the Lean `Database.lean` signature (another repository), PostgreSQL
  support, and a `doc` field for `PostFunction`.
