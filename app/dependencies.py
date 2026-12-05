from functools import lru_cache

from app.clients.llm import GeminiClient
from app.core.config import get_settings
from app.repositories.bigquery_repository import BigQueryRepository
from app.repositories.postgres_repository import PostgresRepository
from app.services.chat_service import ChatService
from app.services.query_router import DataSource, QueryRouter
from app.services.question_analysis_service import QuestionAnalysisService
from app.services.schema_service import SchemaService
from app.services.sql_validator import SqlValidator

PG_RULES = "Use PostgreSQL syntax (ILIKE, DATE_TRUNC, INTERVAL, ::casts, FILTER). Refer to tables by their plain names."
BQ_RULES = (
    "Use GoogleSQL syntax (DATE_TRUNC, SAFE_DIVIDE, UNNEST, TIMESTAMP_SUB). "
    "Refer to tables fully qualified in backticks exactly as listed, e.g. `{project}.{dataset}.orders`."
)


@lru_cache
def get_chat_service() -> ChatService:
    s = get_settings()
    llm = GeminiClient(s)

    pg_repo = PostgresRepository(s)
    pg_schema = SchemaService(pg_repo)
    postgres = DataSource(
        "postgres", "PostgreSQL", PG_RULES, pg_repo, pg_schema,
        SqlValidator("postgres", s.db_schema, s.max_rows, tables=pg_schema.table_names),
    )

    bq_repo = BigQueryRepository(s)
    bq_schema = SchemaService(bq_repo, qualify=lambda n: f"`{s.gcp_project}.{s.bq_dataset}.{n}`")
    bigquery = DataSource(
        "bigquery", "Google BigQuery (GoogleSQL)", BQ_RULES.format(project=s.gcp_project, dataset=s.bq_dataset),
        bq_repo, bq_schema, SqlValidator("bigquery", s.bq_dataset, s.max_rows, project=s.gcp_project),
    )
    return ChatService(s, llm, QuestionAnalysisService(llm), QueryRouter([postgres, bigquery]))
