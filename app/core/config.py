from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # PostgreSQL = the original (operational) data. No default: credentials belong in .env.
    database_url: str
    db_schema: str = "public"

    # Google Cloud (auth = Application Default Credentials, no keys in code)
    gcp_project: str = "jobkhuzi"
    gcp_location: str = "global"  # Vertex AI location
    gemini_model: str = "gemini-3.5-flash-lite"
    llm_timeout_seconds: int = 60

    # BigQuery = the analytics copy of the PostgreSQL data (tables filled by `python -m app.sync`; the dataset must already exist)
    bq_dataset: str = "test-2"
    bq_max_bytes_billed: int = 1_000_000_000  # 1 GB per query

    # Query limits (both engines)
    max_rows: int = 200
    query_timeout_seconds: int = 30

    sql_max_attempts: int = 3
    llm_result_rows: int = 50  # rows shown to Gemini when it writes the answer


@lru_cache
def get_settings() -> Settings:
    return Settings()
