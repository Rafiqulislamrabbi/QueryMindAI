import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.controllers import chat_controller
from app.core.exceptions import QueryMindError

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

app = FastAPI(
    title="QueryMind AI",
    version="3.0.0",
    description="Ask a question in plain English. Gemini writes read-only BigQuery SQL, runs it, and answers from the data.",
)


@app.exception_handler(QueryMindError)
async def handle_known(_: Request, exc: QueryMindError):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.code, "message": exc.message})


@app.exception_handler(Exception)
async def handle_unknown(_: Request, exc: Exception):
    log.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"error": "internal_error", "message": "Something went wrong."})


app.include_router(chat_controller.router)
