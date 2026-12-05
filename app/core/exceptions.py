class QueryMindError(Exception):
    """Base error; `message` is safe to show to clients."""

    status_code = 500
    code = "internal_error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class UnsafeSqlError(QueryMindError):
    status_code = 422
    code = "unsafe_sql"


class SqlExecutionError(QueryMindError):
    status_code = 422
    code = "sql_execution_error"


class QueryTimeoutError(QueryMindError):
    status_code = 504
    code = "query_timeout"


class LLMError(QueryMindError):
    status_code = 502
    code = "llm_error"


class DatabaseError(QueryMindError):
    status_code = 502
    code = "database_error"
