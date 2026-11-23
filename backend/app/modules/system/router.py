from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.errors import problem
from app.modules.auth.deps import DB, CurrentUser
from app.modules.system import service
from app.modules.system.schemas import SystemStatus

router = APIRouter(tags=["system"])


@router.get("/healthz/ready")
async def ready(db: DB) -> JSONResponse:
    """Public readiness: the database answers and has pgvector. 503 otherwise."""
    ok = await service.ready(db)
    return JSONResponse({"status": "ok" if ok else "unavailable"}, status_code=200 if ok else 503)


@router.get("/system/status", response_model=SystemStatus)
async def system_status(user: CurrentUser, db: DB) -> SystemStatus:
    """Health checks, background jobs, recent server errors and versions."""
    return await service.status(db)


def install_error_capture(app: FastAPI) -> None:
    """Unhandled exceptions become a problem+json 500 and an `error_events` row."""

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        user = getattr(request.state, "user_id", None)
        await service.record_error(request.method, request.url.path, exc, user)
        return problem(
            500,
            "internal_error",
            "Something went wrong",
            "An unexpected error happened. It has been recorded.",
            request.url.path,
        )
