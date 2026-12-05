import datetime as dt
import decimal
import uuid

import pytest
from sqlalchemy import BigInteger, Boolean, Date, DateTime, Float, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.services.data_sync_service import DataSyncService, bq_type, bq_value


@pytest.mark.parametrize(
    "sa_type,expected",
    [(Integer(), "INT64"), (BigInteger(), "INT64"), (String(5), "STRING"), (Text(), "STRING"), (Boolean(), "BOOL"),
     (Float(), "FLOAT64"), (Numeric(10, 2), "NUMERIC"), (DateTime(), "DATETIME"), (DateTime(timezone=True), "TIMESTAMP"),
     (Date(), "DATE"), (UUID(), "STRING"), (JSONB(), "STRING")],
)
def test_bq_type(sa_type, expected):
    assert bq_type(sa_type) == expected


def test_bq_value():
    assert bq_value(decimal.Decimal("12.50")) == "12.50"
    assert bq_value(dt.date(2026, 1, 2)) == "2026-01-02"
    assert bq_value(uuid.UUID(int=1)) == str(uuid.UUID(int=1))
    assert bq_value({"a": 1}) == '{"a": 1}' and bq_value(None) is None and bq_value(3) == 3


def test_sync_copies_every_table():
    from app.repositories.types import Table

    class Src:
        def get_tables(self):
            return [Table("orders", "", []), Table("customers", "", [])]

        def read_table(self, name):
            return [("id", Integer()), ("amount", Numeric(10, 2))], [{"id": 1, "amount": decimal.Decimal("5.5")}]

    class Dst:
        def __init__(self):
            self.calls, self.ready = [], False

        def check_dataset(self):
            self.ready = True

        def replace_table(self, name, columns, rows):
            assert self.ready
            self.calls.append((name, columns, rows))

    dst = Dst()
    out = DataSyncService(Src(), dst).run()
    assert out == {"orders": 1, "customers": 1}
    assert dst.calls[0] == ("orders", [("id", "INT64"), ("amount", "NUMERIC")], [{"id": 1, "amount": "5.5"}])
