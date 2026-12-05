from typing import Any

from google.api_core.exceptions import NotFound
from google.cloud import bigquery

from app.core.config import Settings
from app.core.exceptions import DatabaseError


class BigQueryLoader:
    """Write side, used only by the data sync (never by the chat flow)."""

    def __init__(self, settings: Settings, client: bigquery.Client | None = None):
        self._s = settings
        self._client = client or bigquery.Client(project=settings.gcp_project)

    def check_dataset(self) -> None:
        """The sync never creates datasets: the target must already exist."""
        try:
            self._client.get_dataset(f"{self._s.gcp_project}.{self._s.bq_dataset}")
        except NotFound as e:
            raise DatabaseError(
                f"BigQuery dataset '{self._s.bq_dataset}' does not exist. Create it first, or set BQ_DATASET to an existing one."
            ) from e

    def replace_table(self, name: str, columns: list[tuple[str, str]], rows: list[dict[str, Any]]) -> None:
        """Atomically replace the table's contents (full refresh)."""
        table_id = f"{self._s.gcp_project}.{self._s.bq_dataset}.{name}"
        schema = [bigquery.SchemaField(n, t, mode="NULLABLE") for n, t in columns]
        if not rows:
            self._client.delete_table(table_id, not_found_ok=True)
            self._client.create_table(bigquery.Table(table_id, schema=schema))
            return
        config = bigquery.LoadJobConfig(schema=schema, write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE)
        self._client.load_table_from_json(rows, table_id, job_config=config).result()
