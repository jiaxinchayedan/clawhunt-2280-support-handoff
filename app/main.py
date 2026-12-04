"""Member mini-app support hand-off service."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import load_settings
from app.errors import ApiError, api_error_handler
from app.mini.support.api import router as support_router
from app.mini.support.events import InProcessEventBus
from app.mini.support.work_hours import parse_work_hours

settings = load_settings()
# Fail fast: an invalid SUPPORT_WORK_HOURS must stop the service, not degrade silently.
work_segments = parse_work_hours(settings.support_work_hours)

app = FastAPI(title="Member Mini Support API", version="1.0.0")
app.add_exception_handler(ApiError, api_error_handler)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    fields = [".".join(str(part) for part in error.get("loc", ())) for error in exc.errors()]
    return JSONResponse(
        status_code=422,
        content={"error_code": "VALIDATION_ERROR", "message": "请求参数不合法", "fields": fields},
    )


app.state.settings = settings
app.state.work_segments = work_segments
app.state.event_bus = InProcessEventBus()
app.include_router(support_router)


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict[str, str]:
    return {"status": "ok"}
