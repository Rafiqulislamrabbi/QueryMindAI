from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000, examples=["Which product categories earn the most revenue each month?"])


class ChatResponse(BaseModel):
    answer: str
    source: Literal["postgres", "bigquery"] | None = Field(default=None, description="Engine that ran the query.")
    sql: str | None = None
    columns: list[str] = []
    rows: list[dict[str, Any]] = []
