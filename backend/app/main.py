"""App factory. Mounts every module's router under /api/v1 and installs middleware."""

from fastapi import APIRouter, FastAPI
from starlette.middleware.gzip import GZipMiddleware

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.logging import RequestLoggingMiddleware, configure_logging
from app.modules.activity.router import router as activity_router
from app.modules.analytics.router import router as analytics_router
from app.modules.assistant.router import router as assistant_router
from app.modules.auth.csrf import CSRFMiddleware
from app.modules.auth.router import router as auth_router
from app.modules.calendar.router import router as calendar_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.finance.router import router as finance_router
from app.modules.finance.service import register_hooks as register_finance_hooks
from app.modules.fitness.router import router as fitness_router
from app.modules.fitness.service import register_hooks as register_fitness_hooks
from app.modules.goalpilot.router import router as goalpilot_router
from app.modules.goals.router import router as goals_router
from app.modules.habits.router import router as habits_router
from app.modules.habits.service import register_hooks as register_habit_hooks
from app.modules.insights.router import router as insights_router
from app.modules.integrations.router import router as integrations_router
from app.modules.journal.router import router as journal_router
from app.modules.knowledge.router import router as knowledge_router
from app.modules.knowledge.service import register_hooks as register_knowledge_hooks
from app.modules.learning.router import router as learning_router
from app.modules.learning.service import register_hooks as register_learning_hooks
from app.modules.notes.router import router as notes_router
from app.modules.notifications.router import router as notifications_router
from app.modules.planner.router import router as planner_router
from app.modules.projects.router import router as projects_router
from app.modules.projects.service import register_hooks as register_project_hooks
from app.modules.search.router import router as search_router
from app.modules.sessions.focus_router import router as focus_router
from app.modules.sessions.router import router as sessions_router
from app.modules.sessions.service import register_hooks as register_session_hooks
from app.modules.system.router import install_error_capture
from app.modules.system.router import router as system_router
from app.modules.tasks.router import router as tasks_router
from app.modules.tasks.service import register_hooks as register_task_hooks
from app.modules.users.router import router as users_router

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_json)
    # Lower modules learn about higher ones (tasks, sessions, learning, habits, projects,
    # fitness, finance) only through hooks.
    register_task_hooks()
    register_session_hooks()
    register_learning_hooks()
    register_habit_hooks()
    register_project_hooks()
    register_fitness_hooks()
    register_finance_hooks()
    # Notes and the journal re-index through app.shared.indexing.
    register_knowledge_hooks()

    app = FastAPI(
        title="Personal OS API",
        version="0.1.0",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
    )
    install_error_handlers(app)
    install_error_capture(app)
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    # Larger JSON (dashboard, feed, analytics) compresses well; event streams are excluded
    # by Starlette, so the assistant still streams.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    api = APIRouter(prefix=API_PREFIX)

    @api.get("/healthz", tags=["system"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    for router in (
        auth_router,
        users_router,
        goals_router,
        tasks_router,
        calendar_router,
        sessions_router,
        focus_router,
        learning_router,
        habits_router,
        projects_router,
        fitness_router,
        finance_router,
        notes_router,
        journal_router,
        knowledge_router,
        planner_router,
        goalpilot_router,
        dashboard_router,
        insights_router,
        search_router,
        analytics_router,
        assistant_router,
        notifications_router,
        integrations_router,
        activity_router,
        system_router,
    ):
        api.include_router(router)
    app.include_router(api)
    return app


app = create_app()
