import base64
import datetime as dt
import decimal
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class Column:
    name: str  # dotted for nested BigQuery RECORD fields
    type: str
    description: str = ""


@dataclass(frozen=True)
class Table:
    name: str
    description: str
    columns: list[Column]
    relations: list[str] = field(default_factory=list)  # e.g. "FOREIGN KEY (customer_id) -> customers(id)"


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[dict[str, Any]]


class SqlRepository(Protocol):
    def get_tables(self) -> list[Table]: ...

    def execute(self, sql: str) -> QueryResult: ...


def to_jsonable(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return v if v == v and abs(v) != float("inf") else str(v)
    if isinstance(v, decimal.Decimal):
        if not v.is_finite():
            return str(v)
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, (bytes, memoryview)):
        return base64.b64encode(bytes(v)).decode()
    if isinstance(v, dict):
        return {str(k): to_jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [to_jsonable(x) for x in v]
    return str(v)
