# Plan: callback functions (Python functions called by SQLite mid-query)

## Context

`plans/callback.md` proposes letting a MathQL query call selected **Python** functions
inside the `condition` / `output` / `order` clauses, e.g.
`"condition": "non_edges(g.num_vertices, g.num_edges) == 0"`. SQLite can do this:
`connection.create_function(name, n_args, python_fn)` lets SQL call a Python function on
each row. Today only native SQL functions (`SqlFunction`, e.g. `length`) run in those
clauses, and Python functions (`PostFunction`) only run in `postprocess`, after SQLite
has already returned the rows.

The design in `callback.md` fits the code. This plan follows it and adds the places
it misses. Below, "**(new)**" marks something callback.md does not already say.

## How a call flows (the big picture)

1. **Type check**: `typecheck.py` looks up `non_edges` in `Database.sql_context().functions`
   → we add callback functions to that dict.
2. **Compile**: `compile.py` turns `non_edges(...)` into SQL `mathql_non_edges(...)` using
   the `name → sql_name` map → we add callback functions to that map.
3. **Run**: SQLite sees `mathql_non_edges` and calls the Python wrapper we registered on
   the connection with `create_function` → we register it when opening the database.

## Steps (one small change at a time, tests after each)

### 1. `CallbackFunction` + `Database` changes — `src/bridge_mcp/mathql/database.py`
- Add the `CallbackFunction` dataclass from callback.md (`name`, `arg_types`,
  `result_ty`, `implementation: Callable[..., object]`, `doc: str = ""`, a
  `sql_name` property returning `f"mathql_{self.name}"`, `signature()`).
- `Database`: new field `callback_functions: tuple[CallbackFunction, ...] = ()`.
- `Database.__post_init__`: raise `ValueError` if a name appears in both
  `sql_functions` and `callback_functions` (or twice in either).
- `sql_context()` (line 133): `functions` built from
  `(*self.sql_functions, *self.callback_functions)`.
- `describe()` (line 144): add the `"functions"` list (name, arguments, result, doc)
  for the callback functions.
- **(new)** Check that `tests/test_database.py::test_describe` and the other
  `describe()` tests still pass. They read keys and do not compare the whole dict, so
  adding a key should be safe.

### 2. Compile — `src/bridge_mcp/mathql/compile.py:255`
- `functions = {f.name: f.sql_name for f in (*database.sql_functions, *database.callback_functions)}`.
  Nothing else changes: `SqlContext.function_name` (line 48) already uses this map.

### 3. The SQLite wrapper — `src/bridge_mcp/mathql/execute.py`
- Import `CallbackFunction`.
- Add `_encode_cell(ty, value)`, `_as_callback(function)` and
  `register_callbacks(connection, database)` exactly as callback.md shows. They reuse the
  existing `_decode_cell` (line 46), `_as_int` / `_as_bool` / `_as_str` (lines 74–93)
  and `canonical` (line 69).
- Keep the behaviour described in callback.md: a NULL argument gives NULL; a
  `MathQLError` / `ValueError` / `ArithmeticError` from the function gives NULL for that
  row; a result of the wrong type (caught by `_encode_cell`) stops the query.
- **(new)** What the user sees when a query stops: SQLite turns the error into
  `sqlite3.OperationalError`. The `query` tool only catches `MathQLError` and
  `ValueError` (`failure.py` `anticipating`), so this shows up as a server crash. That
  is fine here, because a wrong result type is a bug in our own Python code.
- Status: done.

### Security: nobody outside the server can add a function
Goal: whoever sends requests to the server (an AI client, a user) can call only the
functions we wrote, and can never add a function of their own.

Why this already holds, without new code:
- **SQL has no statement that creates a function.** In SQLite, a new function can come
  from only two places:
  1. Python code inside the server calling `create_function`. Only our own code can do
     that, and only `_open` does (step 4).
  2. Loading a compiled extension with `SELECT load_extension(...)`. `open_read_only`
     turns extension loading off (`connection.py:40`), and the authorizer refuses it too.
- **The `sql` tool** runs raw SQL on the same connection. `restrict_to_queries` admits a
  `SELECT` and nothing else, so `CREATE`, `ATTACH`, `PRAGMA`, triggers and views end in
  "not authorized". Checked on a server-style connection: all refused, and
  `SELECT my_function(1)` fails with `no such function`.
- **The `query` tool** only accepts functions the `Database` declares: an unknown name
  fails type checking with `MathQLError: unknown function`.

Tests that already guard this (keep them passing):
- `tests/test_connection.py`: `test_everything_but_a_query_is_refused`,
  `test_an_extension_does_not_load`.
- `tests/test_sql_tool.py`: `test_a_statement_beyond_a_query_is_reported` (includes
  `load_extension`).

What this means for writing callback functions:
- The `sql` tool can call our functions directly, e.g.
  `SELECT mathql_non_edges('abc', 2.5)`. There, nothing checks the argument types first,
  so a callback function may receive any value. Rules for every callback function:
  - it only computes a value from its arguments: no files, no network, no database
    writes, no shell commands;
  - a bad argument may end in an error, but never in a crash of the server. The `sql`
    tool already reports a `sqlite3.Error` as a normal tool error.
- New test (step 9): through the `sql` tool, calling `mathql_non_edges` with text
  arguments is reported as a tool error.

Out of reach of any guard: someone who can change the server's Python code can do
anything the server can, so a register-once check would not stop them. That is why this
plan does not add one.

### 4. Register on the served connections — `src/bridge_mcp/databases.py` `_open`
- Order in `_open`, set up first and lock last:
  1. `open_read_only(path)`
  2. `register_callbacks(connection, database)`
  3. `restrict_to_queries(connection)`
  4. `safe_alias_predicate(connection, database)`
- `_open` is the only place in `src` that registers callback functions. Every served
  connection gets them once, when it is opened. The authorizer already allows
  `SQLITE_FUNCTION` (`connection.py:13`), so queries may call them.
- **(new) "close connection after `_open`" TODO**: if anything after `open_read_only`
  raises (`register_callbacks`, `safe_alias_predicate`), the connection stays open and
  is never used. Fix: wrap the setup in `try` / `except BaseException:
  connection.close(); raise`. Do this as its own small step so the change is easy to
  follow.

### 5. First function — new `src/bridge_mcp/mathql/databases/functions.py`
- `_non_edges(n: int, m: int) -> int` and `NON_EDGES = CallbackFunction(...)`, as in
  callback.md.

### 6. Wire into `math_data` — `src/bridge_mcp/mathql/databases/math_data.py`
- Import `functions`; add the "complete graphs" `Example`; pass
  `callback_functions=(functions.NON_EDGES,)`.

### 7. Instructions text — `src/bridge_mcp/mathql/tools.py` `_database_section`
- Before the `### Examples` line, add a `### Functions` section, but only when
  `schema["functions"]` is not empty (code in callback.md).

### 8. **(new)** Fix tests that open their own connections
SQLite checks function names when it **prepares** a query, so a query that uses
`non_edges` fails with "no such function" on a connection where we did not call
`register_callbacks`.
- `tests/test_wellformed_sql.py` fixture `connection` (line 61): call
  `register_callbacks(conn, math_data.database)`. Without it,
  `test_every_published_example_parses` fails on the new example.
- `tests/test_execute.py` fixture `connection` (line 18): same, so end-to-end tests can
  use callback functions.

### 9. New tests (from callback.md TODO)
- `tests/toy.py`: add a callback function to the toy `DATABASE`, e.g.
  `CallbackFunction("double", (IntType(),), IntType(), lambda x: 2 * x)`.
- Tests:
  - `tests/test_compile.py`: `double(g.n)` compiles to SQL containing `mathql_double(`.
  - `tests/test_typecheck.py`: wrong argument type to a callback function is rejected.
  - `tests/test_database.py`: a duplicate name in `sql_functions` / `callback_functions`
    raises `ValueError`; `describe()["functions"]` lists the callback function.
  - `tests/test_execute.py` (new focused tests that use an in-memory
    `sqlite3.connect(":memory:")` and `register_callbacks` on a tiny `CallbackFunction`
    list, plus one end-to-end run of the `non_edges` example on the real DB):
    - a query whose condition calls the function returns the expected rows;
    - a NULL argument gives NULL and the implementation is **not** called (use a
      function that records whether it ran);
    - a function raising `MathQLError` gives NULL for that row only;
    - a function returning the wrong type makes the query raise
      `sqlite3.OperationalError`;
    - `_encode_cell` round-trips with `_decode_cell` for int, bool, string, list.
  - `tests/test_sql_tool.py`: `SELECT mathql_non_edges('abc', 'x')` through the `sql`
    tool is reported as a `ToolError`, not a crash.

## Out of scope
- Lean `Database.lean` signature (a different repository). callback.md suggests using
  the same shape as `sqlFunction`. Note it as a follow-up there.
- PostgreSQL (needs `CREATE FUNCTION` on the server, as callback.md explains).
- Adding `doc` to `PostFunction`.

## Verification
Run after each step, and all of them at the end:
- `pytest`
- `mypy src`
- `ruff check .`
- `ruff format --check .`

Manual end-to-end check: start the server, call the `query` tool with
`{"domains": [["g","Graph"]], "output": [["graph6","g.graph6"],["n","g.num_vertices"]],
"condition": "non_edges(g.num_vertices, g.num_edges) == 0"}`. Expect only complete
graphs (K1, K2, K3, …). Also check that `describe` lists `non_edges` under `functions`.
