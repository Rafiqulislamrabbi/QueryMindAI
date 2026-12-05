import concurrent.futures

from google.api_core import exceptions as gexc
from google.cloud import bigquery

from app.core.config import Settings
from app.core.exceptions import DatabaseError, QueryTimeoutError, SqlExecutionError
from app.repositories.types import Column, QueryResult, Table, to_jsonable


def _flatten(fields, prefix: str = "") -> list[Column]:
    out: list[Column] = []
    for f in fields:
        out.append(Column(f"{prefix}{f.name}", f"{f.field_type}{' REPEATED' if f.mode == 'REPEATED' else ''}", f.description or ""))
        if f.fields:
            out.extend(_flatten(f.fields, f"{prefix}{f.name}."))
    return out


class BigQueryRepository:
    """The analytics copy of the data (read side)."""

    def __init__(self, settings: Settings, client: bigquery.Client | None = None):
        self._s = settings
        self._client = client or bigquery.Client(project=settings.gcp_project)

    def get_tables(self) -> list[Table]:
        ds = f"{self._s.gcp_project}.{self._s.bq_dataset}"
        try:
            tables = (self._client.get_table(r) for r in self._client.list_tables(ds))
            return [Table(t.table_id, t.description or "", _flatten(t.schema)) for t in tables]
        except gexc.GoogleAPICallError as e:
            raise DatabaseError(f"BigQuery dataset '{self._s.bq_dataset}' is not readable.") from e

    def execute(self, sql: str) -> QueryResult:
        s = self._s
        config = bigquery.QueryJobConfig(
            use_legacy_sql=False,
            maximum_bytes_billed=s.bq_max_bytes_billed,
            job_timeout_ms=s.query_timeout_seconds * 1000,
            labels={"app": "querymind"},
        )
        job = None
        try:
            job = self._client.query(sql, job_config=config)
            it = job.result(timeout=s.query_timeout_seconds, max_results=s.max_rows)
            rows = [{k: to_jsonable(v) for k, v in dict(r).items()} for r in it]
            return QueryResult([f.name for f in it.schema or []], rows)
        except (concurrent.futures.TimeoutError, gexc.DeadlineExceeded) as e:
            if job:
                job.cancel()
            raise QueryTimeoutError(f"The query took longer than {s.query_timeout_seconds}s and was cancelled.") from e
        except gexc.BadRequest as e:
            raise SqlExecutionError((getattr(e, "message", "") or str(e)).splitlines()[0][:500]) from e
        except gexc.GoogleAPICallError as e:
            raise DatabaseError("BigQuery is unavailable or access was denied.") from e
