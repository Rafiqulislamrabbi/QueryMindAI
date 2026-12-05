import pytest

from app.core.exceptions import UnsafeSqlError
from app.services.sql_validator import SqlValidator

BQ = SqlValidator("bigquery", "ecommerce", 100, project="proj")
PG = SqlValidator("postgres", "public", 100, tables=lambda: {"orders", "customers"})

COMMON_BAD = [
    "", "DELETE FROM {t}", "UPDATE {t} SET a=1", "INSERT INTO {t} (a) VALUES (1)", "DROP TABLE {t}",
    "CREATE TABLE x AS SELECT 1", "SELECT 1; DROP TABLE {t}", "SELECT * FROM {t}; SELECT * FROM {t}", "SELEC nonsense",
]


def test_limits_applied():
    assert BQ.validate("SELECT a FROM `proj.ecommerce.orders`").endswith("LIMIT 100")
    assert PG.validate("SELECT a FROM orders").endswith("LIMIT 100")
    assert PG.validate("SELECT a FROM public.orders LIMIT 100000").endswith("LIMIT 100")
    assert PG.validate("SELECT a FROM orders LIMIT 5").endswith("LIMIT 5")
    out = PG.validate("SELECT a FROM orders UNION ALL SELECT a FROM customers")
    assert out.upper().startswith("SELECT * FROM (") and out.endswith("LIMIT 100")


def test_complex_analytics_allowed():
    BQ.validate(
        "WITH m AS (SELECT DATE_TRUNC(DATE(order_date), MONTH) mth, SUM(total_amount) s FROM `proj.ecommerce.orders` GROUP BY 1) "
        "SELECT mth, s, SAFE_DIVIDE(s, SUM(s) OVER ()) share, LAG(s) OVER (ORDER BY mth) prev FROM m ORDER BY mth"
    )
    PG.validate(
        "WITH t AS (SELECT customer_id, SUM(total_amount) s FROM orders WHERE order_date >= NOW() - INTERVAL '30 days' GROUP BY 1) "
        "SELECT c.full_name, t.s::numeric / 2 AS half, 'a:b%' AS lit FROM t JOIN customers c ON c.id = t.customer_id ORDER BY t.s DESC"
    )
    PG.validate("SELECT d FROM generate_series(1,3) AS d")


@pytest.mark.parametrize("sql", COMMON_BAD)
def test_common_rejections_bigquery(sql):
    with pytest.raises(UnsafeSqlError):
        BQ.validate(sql.format(t="ecommerce.orders"))


@pytest.mark.parametrize("sql", COMMON_BAD)
def test_common_rejections_postgres(sql):
    with pytest.raises(UnsafeSqlError):
        PG.validate(sql.format(t="orders"))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM EXTERNAL_QUERY('c', 'select 1')",
        "SELECT * FROM ML.PREDICT(MODEL ecommerce.m, TABLE ecommerce.orders)",
        "EXPORT DATA OPTIONS(uri='gs://b/*') AS SELECT 1",
        "SELECT * FROM test.lakes",
        "SELECT * FROM `other.ecommerce.orders`",
        "SELECT * FROM orders",
        "SELECT * FROM ecommerce.INFORMATION_SCHEMA.TABLES",
        "SELECT * FROM ecommerce.orders_*",
        "SELECT * FROM ecommerce.orders JOIN test.x USING (a)",
        "SELECT (SELECT COUNT(*) FROM test.x) FROM ecommerce.orders",
    ],
)
def test_bigquery_specific_rejections(sql):
    with pytest.raises(UnsafeSqlError):
        BQ.validate(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "TRUNCATE orders", "COPY orders TO '/tmp/x'", "SELECT * INTO newt FROM orders", "SELECT * FROM orders FOR UPDATE",
        "WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d",
        "SELECT pg_sleep(100)", "SELECT pg_read_file('/etc/passwd')", "SELECT * FROM dblink('x','select 1') AS t(a int)",
        "SELECT set_config('x','y',false)", "SELECT nextval('s')",
        "SELECT * FROM pg_catalog.pg_user", "SELECT * FROM pg_shadow", "SELECT * FROM information_schema.tables",
        "SELECT * FROM other_schema.orders", "SELECT * FROM otherdb.public.orders", "SELECT * FROM secrets",
        "SELECT * FROM orders JOIN secrets USING (id)", "SELECT (SELECT COUNT(*) FROM secrets) FROM orders",
    ],
)
def test_postgres_specific_rejections(sql):
    with pytest.raises(UnsafeSqlError):
        PG.validate(sql)
