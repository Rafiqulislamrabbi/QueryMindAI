import logging
from typing import Any

from sqlalchemy import MetaData, create_engine, inspect, select
from sqlalchemy import Table as SaTable
from sqlalchemy.exc import DBAPIError, OperationalError

from app.core.config import Settings
from app.core.exceptions import DatabaseError, QueryTimeoutError, SqlExecutionError
from app.repositories.types import Column, QueryResult, Table, to_jsonable

log = logging.getLogger(__name__)


class PostgresRepository:
    """The original data. Every connection is read-only with a server-side statement timeout."""

    def __init__(self, settings: Settings):
        self._s = settings
        options = f"-c default_transaction_read_only=on -c statement_timeout={settings.query_timeout_seconds * 1000}"
        self._engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args={"options": options})

    def get_tables(self) -> list[Table]:
        schema = self._s.db_schema
        try:
            insp = inspect(self._engine)
            tables = []
            for name in sorted(insp.get_table_names(schema=schema)):
                pk = set(insp.get_pk_constraint(name, schema=schema).get("constrained_columns") or [])
                cols = [
                    Column(c["name"], f"{c['type']}{' PRIMARY KEY' if c['name'] in pk else ''}", c.get("comment") or "")
                    for c in insp.get_columns(name, schema=schema)
                ]
                rels = [
                    f"FOREIGN KEY ({', '.join(fk['constrained_columns'])}) -> {fk['referred_table']}({', '.join(fk['referred_columns'])})"
                    for fk in insp.get_foreign_keys(name, schema=schema)
                ]
                tables.append(Table(name, insp.get_table_comment(name, schema=schema).get("text") or "", cols, rels))
            return tables
        except DBAPIError as e:
            log.exception("PostgreSQL schema read failed")
            raise DatabaseError("Could not read the PostgreSQL schema.") from e

    def execute(self, sql: str) -> QueryResult:
        try:
            with self._engine.connect() as conn:
                # exec_driver_sql: no bind-parameter parsing, so ':' and '%' in the SQL are left alone
                result = conn.exec_driver_sql(sql)
                columns = list(result.keys())
                rows = [{c: to_jsonable(v) for c, v in zip(columns, r)} for r in result.fetchmany(self._s.max_rows)]
            return QueryResult(columns, rows)
        except DBAPIError as e:
            code = getattr(e.orig, "pgcode", None)
            if code == "57014":  # statement_timeout
                raise QueryTimeoutError(f"The query took longer than {self._s.query_timeout_seconds}s and was cancelled.") from e
            if isinstance(e, OperationalError) and code is None:
                raise DatabaseError("The PostgreSQL database is unavailable.") from e
            diag = getattr(getattr(e.orig, "diag", None), "message_primary", None)
            raise SqlExecutionError((diag or str(e.orig)).splitlines()[0][:500]) from e

    # ---- used only by the data sync -------------------------------------
    def read_table(self, name: str) -> tuple[list[tuple[str, Any]], list[dict[str, Any]]]:
        """Return ([(column, sqlalchemy_type)], rows) for a whole table (names come from get_tables)."""
        try:
            t = SaTable(name, MetaData(), autoload_with=self._engine, schema=self._s.db_schema)
            with self._engine.connect() as conn:
                rows = [dict(r._mapping) for r in conn.execute(select(t))]
            return [(c.name, c.type) for c in t.columns], rows
        except DBAPIError as e:
            raise DatabaseError(f"Could not read table '{name}'.") from e
