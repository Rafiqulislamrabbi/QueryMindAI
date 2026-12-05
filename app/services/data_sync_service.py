"""PostgreSQL (original data) -> BigQuery (analytics data), full refresh per table."""
import base64
import datetime as dt
import decimal
import json
import logging
import uuid
from typing import Any

from app.repositories.bigquery_loader import BigQueryLoader
from app.repositories.postgres_repository import PostgresRepository

log = logging.getLogger(__name__)


def bq_type(sa_type: Any) -> str:
    try:
        py = sa_type.python_type
    except NotImplementedError:
        return "STRING"
    if py is bool:
        return "BOOL"
    if py is int:
        return "INT64"
    if py is float:
        return "FLOAT64"
    if py is decimal.Decimal:
        return "NUMERIC"
    if py is dt.datetime:
        return "TIMESTAMP" if getattr(sa_type, "timezone", False) else "DATETIME"
    if py is dt.date:
        return "DATE"
    if py is dt.time:
        return "TIME"
    if py is bytes:
        return "BYTES"
    return "STRING"


def bq_value(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, decimal.Decimal):
        return str(v)
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, (bytes, memoryview)):
        return base64.b64encode(bytes(v)).decode()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(v, default=str)
    return str(v)


class DataSyncService:
    def __init__(self, source: PostgresRepository, target: BigQueryLoader):
        self._source, self._target = source, target

    def run(self) -> dict[str, int]:
        """Copy every PostgreSQL table to BigQuery. Returns {table: rows_copied}."""
        self._target.check_dataset()
        copied: dict[str, int] = {}
        for table in self._source.get_tables():
            columns, rows = self._source.read_table(table.name)
            self._target.replace_table(
                table.name,
                [(name, bq_type(t)) for name, t in columns],
                [{k: bq_value(v) for k, v in row.items()} for row in rows],
            )
            copied[table.name] = len(rows)
            log.info("synced %s: %d rows", table.name, len(rows))
        return copied
