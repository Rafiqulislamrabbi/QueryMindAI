"""Static check of Gemini-generated SQL for either engine.

One read-only SELECT only, restricted to the engine's own tables, LIMIT forced.
"""
from collections.abc import Callable

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.core.exceptions import UnsafeSqlError

_FORBIDDEN_NODES = tuple(
    getattr(exp, n)
    for n in (
        "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "Command", "Set", "Use", "Copy",
        "TruncateTable", "Grant", "Export", "Pragma", "Into", "Transaction", "Commit", "Rollback", "Lock",
    )
    if hasattr(exp, n)
)
_FORBIDDEN_FUNCTIONS = {
    "EXTERNAL_QUERY", "EXTERNAL_OBJECT_TRANSFORM", "SESSION_USER", "CURRENT_USER", "VERSION",
    "SET_CONFIG", "CURRENT_SETTING", "NEXTVAL", "SETVAL", "QUERY_TO_XML", "TABLE_TO_XML",
}
_FORBIDDEN_PREFIXES = ("ML.", "PG_", "DBLINK", "LO_", "XPATH_TABLE")
_PG_SYSTEM_SCHEMAS = {"pg_catalog", "information_schema", "pg_toast"}


class SqlValidator:
    """
    dialect:   "bigquery" or "postgres"
    namespace: BigQuery dataset / PostgreSQL schema the queries may touch
    project:   BigQuery project (BigQuery only)
    tables:    callable returning the lowercase table names that exist (optional extra allow-list)
    """

    def __init__(self, dialect: str, namespace: str, max_rows: int, project: str | None = None,
                 tables: Callable[[], set[str]] | None = None):
        self._dialect, self._ns, self._max_rows = dialect, namespace.lower(), max_rows
        self._project, self._tables = (project or "").lower(), tables

    def validate(self, sql: str) -> str:
        """Return safe SQL (with a LIMIT) or raise UnsafeSqlError."""
        sql = (sql or "").strip()
        if not sql or len(sql) > 20_000:
            raise UnsafeSqlError("The generated SQL was empty or too long.")
        try:
            statements = [s for s in sqlglot.parse(sql, read=self._dialect) if s is not None]
        except SqlglotError as e:
            raise UnsafeSqlError(f"SQL syntax error: {str(e).splitlines()[0][:300]}") from e
        if len(statements) != 1:
            raise UnsafeSqlError("Exactly one SELECT statement is allowed.")
        root = statements[0]
        if not isinstance(root, (exp.Select, exp.SetOperation)) or root.find(*_FORBIDDEN_NODES):
            raise UnsafeSqlError("Only read-only SELECT queries are allowed.")

        for fn in root.find_all(exp.Func):
            self._check_function((fn.name if isinstance(fn, exp.Anonymous) else fn.key).upper())
        self._check_tables(root)
        return self._with_limit(root).sql(dialect=self._dialect, comments=False)

    @staticmethod
    def _check_function(name: str) -> None:
        if name in _FORBIDDEN_FUNCTIONS or name.startswith(_FORBIDDEN_PREFIXES):
            raise UnsafeSqlError(f"Function {name} is not allowed.")

    def _check_tables(self, root: exp.Expression) -> None:
        bq = self._dialect == "bigquery"
        ctes = {c.alias_or_name.lower() for c in root.find_all(exp.CTE)}
        known = self._tables() if self._tables else None
        for t in root.find_all(exp.Table):
            if isinstance(t.this, exp.Func):  # table-valued function
                if bq:
                    raise UnsafeSqlError("Table functions are not allowed.")
                self._check_function((t.this.name if isinstance(t.this, exp.Anonymous) else t.this.key).upper())
                continue
            project, ns, name = t.catalog.lower(), t.db.lower(), t.name.lower()
            if not ns and not project and name in ctes:
                continue
            if "information_schema" in f"{ns}.{name}" or name.startswith(("__", "pg_")) or "*" in name or ns in _PG_SYSTEM_SCHEMAS:
                raise UnsafeSqlError("System, metadata and wildcard tables are not allowed.")
            if bq:
                if not ns:
                    raise UnsafeSqlError(f"Table '{t.name}' must be written as `{self._ns}.table`.")
                if ns != self._ns or (project and project != self._project):
                    raise UnsafeSqlError(f"Only tables in dataset '{self._ns}' can be queried.")
            else:
                if project or (ns and ns != self._ns):
                    raise UnsafeSqlError(f"Only tables in schema '{self._ns}' can be queried.")
            if known is not None and name not in known:
                raise UnsafeSqlError(f"Table '{t.name}' does not exist or is not available.")

    def _with_limit(self, root: exp.Expression) -> exp.Expression:
        if isinstance(root, exp.Select):
            lim = root.args.get("limit")
            val = lim.expression if lim else None
            if isinstance(val, exp.Literal) and val.is_int and int(val.name) <= self._max_rows:
                return root
            return root.limit(self._max_rows, copy=True)
        return exp.select("*").from_(root.subquery("q")).limit(self._max_rows)
