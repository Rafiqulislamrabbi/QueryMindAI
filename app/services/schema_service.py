import threading
import time
from collections.abc import Callable

from app.repositories.types import SqlRepository, Table

_TTL = 600  # seconds


class SchemaService:
    """Describes one engine's tables to Gemini (cached for a few minutes)."""

    def __init__(self, repo: SqlRepository, qualify: Callable[[str], str] = lambda n: n):
        self._repo, self._qualify = repo, qualify
        self._lock = threading.Lock()
        self._cache: tuple[float, list[Table], str] | None = None

    def tables(self) -> list[Table]:
        return self._load()[1]

    def table_names(self) -> set[str]:
        return {t.name.lower() for t in self.tables()}

    def describe(self) -> str:
        return self._load()[2]

    def _load(self) -> tuple[float, list[Table], str]:
        with self._lock:
            if self._cache and time.monotonic() - self._cache[0] < _TTL:
                return self._cache
            tables = self._repo.get_tables()
            blocks = []
            for t in tables:
                lines = [f"Table {self._qualify(t.name)}" + (f" -- {t.description}" if t.description else "")]
                lines += [f"  - {c.name} {c.type}" + (f" -- {c.description}" if c.description else "") for c in t.columns]
                lines += [f"  - {r}" for r in t.relations]
                blocks.append("\n".join(lines))
            self._cache = (time.monotonic(), tables, "\n\n".join(blocks))
            return self._cache
