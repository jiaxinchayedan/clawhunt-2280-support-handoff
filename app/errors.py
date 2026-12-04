"""API error type with stable machine-readable error_code."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status_code: int, error_code: str, message: str, **extra: object) -> None:
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        self.extra = extra
        super().__init__(message)


async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    body: dict[str, object] = {"error_code": exc.error_code, "message": exc.message}
    body.update(exc.extra)
    return JSONResponse(status_code=exc.status_code, content=body)
