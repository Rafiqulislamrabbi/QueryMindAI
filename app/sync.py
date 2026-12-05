"""Run the PostgreSQL -> BigQuery sync:  python -m app.sync   (schedule it with cron / Cloud Scheduler)"""
import logging

from app.core.config import get_settings
from app.repositories.bigquery_loader import BigQueryLoader
from app.repositories.postgres_repository import PostgresRepository
from app.services.data_sync_service import DataSyncService


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    result = DataSyncService(PostgresRepository(s), BigQueryLoader(s)).run()
    print(f"Synced {len(result)} tables into {s.gcp_project}.{s.bq_dataset}: {result}")


if __name__ == "__main__":
    main()
