import logging
from dataclasses import dataclass
from typing import Literal

from app.core.exceptions import DatabaseError, QueryMindError
from app.repositories.types import SqlRepository
from app.services.schema_service import SchemaService
from app.services.sql_validator import SqlValidator

log = logging.getLogger(__name__)

Target = Literal["postgres", "bigquery"]


@dataclass(frozen=True)
class DataSource:
    name: Target
    dialect_label: str  # shown to Gemini
    dialect_rules: str
    repo: SqlRepository
    schema: SchemaService
    validator: SqlValidator


class QueryRouter:
    """Maps Gemini's choice to a data source, falling back to the other one if it is unavailable
    (e.g. BigQuery before the first sync)."""

    def __init__(self, sources: list[DataSource]):
        self._sources = {s.name: s for s in sources}

    def available(self) -> list[DataSource]:
        out = []
        for s in self._sources.values():
            try:
                if s.schema.tables():
                    out.append(s)
            except DatabaseError:
                log.warning("data source %s is not available", s.name)
        return out

    def route(self, target: Target) -> DataSource:
        avail = {s.name: s for s in self.available()}
        if not avail:
            raise QueryMindError("No data source is available.")
        return avail.get(target) or next(iter(avail.values()))
