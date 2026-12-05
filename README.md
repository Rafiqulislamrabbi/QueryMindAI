# QueryMind AI

`POST /api/v1/chat` with `{"question": "..."}` → answer + the SQL + result rows + which engine ran it.

```
Question → Controller → ChatService → QuestionAnalysisService (Gemini) → QueryRouter
        → PostgreSQL (original data)  or  BigQuery (analytics copy)
        → SQL generation (Gemini) → SQL validation → execution → answer (Gemini)

PostgreSQL ──(python -m app.sync)──► BigQuery
```

- **postgres**: always-current records, lookups, simple filters.
- **bigquery**: heavy analytics (aggregations, trends, rankings, comparisons). If it has no data yet, the router falls back to postgres.

```bash
.venv/bin/pip install -r requirements.txt
gcloud auth application-default login
# edit .env: set DATABASE_URL, GCP_PROJECT, BQ_DATASET
.venv/bin/python -m app.sync          # copy PostgreSQL tables -> existing BigQuery dataset (full refresh)
.venv/bin/uvicorn main:app --reload   # Swagger at /docs
.venv/bin/python -m pytest
```

Layout: `controllers/` → `services/` → `repositories/` (+ `dto/`, `clients/llm.py`, `core/`, `sync.py`).

Safety: one SELECT only; each engine limited to its own schema/dataset; LIMIT forced; PostgreSQL connection is read-only with a
statement timeout; BigQuery has a byte cap and timeout; chat never writes to BigQuery; `app.sync` only loads tables into an existing dataset and never creates one.

## Docker
```bash
docker compose up -d --build     # API on http://127.0.0.1:8080/docs
docker compose logs -f           # watch logs
docker compose down              # stop
docker compose run --rm querymind python -m app.sync   # PostgreSQL -> BigQuery sync
```
Needs `.env` and Google credentials (`gcloud auth application-default login`). Change the port with `PORT=9000 docker compose up -d`.
