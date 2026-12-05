import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import LLMError, SqlExecutionError
from app.dependencies import get_chat_service
from app.dto.chat_dto import ChatRequest
from app.main import app
from app.repositories.types import Column, QueryResult, Table
from app.services.chat_service import ChatService, SqlPlan
from app.services.query_router import DataSource, QueryRouter
from app.services.question_analysis_service import Analysis, QuestionAnalysisService
from app.services.schema_service import SchemaService
from app.services.sql_validator import SqlValidator

S = Settings(database_url="x", gcp_project="proj", bq_dataset="ecommerce")
ROW = QueryResult(["n"], [{"n": 7}])


class FakeLLM:
    """Returns queued objects in order: Analysis first, then SqlPlans."""

    def __init__(self, *queue):
        self.queue, self.calls = list(queue), []

    def generate_structured(self, system, turns, schema):
        self.calls.append((system, list(turns)))
        return self.queue.pop(0)

    def generate_text(self, system, turns):
        return "There are 7."


class FakeRepo:
    def __init__(self, results=(), errors=(), tables=(Table("orders", "", [Column("n", "INT64")]),), fail_schema=False):
        self.results, self.errors, self.executed, self._tables, self.fail_schema = list(results), list(errors), [], list(tables), fail_schema

    def get_tables(self):
        if self.fail_schema:
            from app.core.exceptions import DatabaseError
            raise DatabaseError("no dataset")
        return self._tables

    def execute(self, sql):
        self.executed.append(sql)
        if self.errors:
            raise self.errors.pop(0)
        return self.results.pop(0)


def build(llm, pg: FakeRepo, bq: FakeRepo):
    pg_schema = SchemaService(pg)
    bq_schema = SchemaService(bq, qualify=lambda n: f"`proj.ecommerce.{n}`")
    router = QueryRouter([
        DataSource("postgres", "PostgreSQL", "pg rules", pg, pg_schema, SqlValidator("postgres", "public", 200, tables=pg_schema.table_names)),
        DataSource("bigquery", "BigQuery", "bq rules", bq, bq_schema, SqlValidator("bigquery", "ecommerce", 200, project="proj")),
    ])
    return ChatService(S, llm, QuestionAnalysisService(llm), router)


PG_SQL = SqlPlan(intent="query", sql="SELECT COUNT(*) AS n FROM orders")
BQ_SQL = SqlPlan(intent="query", sql="SELECT COUNT(*) AS n FROM `proj.ecommerce.orders`")


def test_routes_to_bigquery():
    pg, bq = FakeRepo(), FakeRepo([ROW])
    r = build(FakeLLM(Analysis(intent="query", target="bigquery"), BQ_SQL), pg, bq).ask(ChatRequest(question="trend?"))
    assert r.source == "bigquery" and r.rows == [{"n": 7}] and bq.executed and not pg.executed


def test_routes_to_postgres():
    pg, bq = FakeRepo([ROW]), FakeRepo()
    r = build(FakeLLM(Analysis(intent="query", target="postgres"), PG_SQL), pg, bq).ask(ChatRequest(question="order 5?"))
    assert r.source == "postgres" and pg.executed and not bq.executed


def test_falls_back_to_postgres_when_bigquery_not_synced():
    pg, bq = FakeRepo([ROW]), FakeRepo(fail_schema=True)
    llm = FakeLLM(Analysis(intent="query", target="bigquery"), PG_SQL)
    r = build(llm, pg, bq).ask(ChatRequest(question="trend?"))
    assert r.source == "postgres" and r.rows
    assert "Tables in postgres" in llm.calls[0][0] and "Tables in bigquery" not in llm.calls[0][0]


def test_engine_specific_prompt():
    llm = FakeLLM(Analysis(intent="query", target="bigquery"), BQ_SQL)
    build(llm, FakeRepo(), FakeRepo([ROW])).ask(ChatRequest(question="x"))
    assert "BigQuery" in llm.calls[1][0] and "`proj.ecommerce.orders`" in llm.calls[1][0] and "bq rules" in llm.calls[1][0]


def test_reply_intent_skips_databases():
    pg, bq = FakeRepo(), FakeRepo()
    r = build(FakeLLM(Analysis(intent="reply", message="Hello!")), pg, bq).ask(ChatRequest(question="hi"))
    assert r.answer == "Hello!" and r.source is None and not pg.executed and not bq.executed


def test_unsafe_sql_retried_with_feedback():
    pg = FakeRepo([ROW])
    llm = FakeLLM(Analysis(intent="query", target="postgres"), SqlPlan(intent="query", sql="DELETE FROM orders"), PG_SQL)
    r = build(llm, pg, FakeRepo()).ask(ChatRequest(question="x"))
    assert r.rows and len(pg.executed) == 1 and "failed" in llm.calls[2][1][-1][1]


def test_database_error_retried_then_gives_up():
    pg = FakeRepo(errors=[SqlExecutionError("bad")] * 3)
    llm = FakeLLM(Analysis(intent="query", target="postgres"), PG_SQL, PG_SQL, PG_SQL)
    r = build(llm, pg, FakeRepo()).ask(ChatRequest(question="x"))
    assert r.sql is None and "couldn't" in r.answer


def test_no_data_and_unanswerable():
    llm = FakeLLM(Analysis(intent="query", target="postgres"), PG_SQL)
    r = build(llm, FakeRepo([QueryResult(["n"], [])]), FakeRepo()).ask(ChatRequest(question="x"))
    assert "no matching data" in r.answer
    llm = FakeLLM(Analysis(intent="query", target="postgres"), SqlPlan(intent="reply", message="No such data."))
    assert build(llm, FakeRepo(), FakeRepo()).ask(ChatRequest(question="x")).answer == "No such data."


def test_api_contract_and_errors():
    svc = build(FakeLLM(Analysis(intent="query", target="postgres"), PG_SQL), FakeRepo([ROW]), FakeRepo())
    app.dependency_overrides[get_chat_service] = lambda: svc
    c = TestClient(app, raise_server_exceptions=False)
    assert c.post("/api/v1/chat", json={"question": "how many?"}).json()["rows"] == [{"n": 7}]
    assert c.post("/api/v1/chat", json={"question": ""}).status_code == 422
    assert list(c.get("/openapi.json").json()["paths"]) == ["/api/v1/chat"]

    class Boom(FakeLLM):
        def generate_structured(self, *a):
            raise LLMError("down")

    app.dependency_overrides[get_chat_service] = lambda: build(Boom(), FakeRepo(), FakeRepo())
    r = c.post("/api/v1/chat", json={"question": "x"})
    assert r.status_code == 502 and r.json()["error"] == "llm_error"
    app.dependency_overrides.clear()
