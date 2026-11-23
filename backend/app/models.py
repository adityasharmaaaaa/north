"""Imports every module's models so Base.metadata is complete (Alembic, tests)."""


def load_all_models() -> None:
    from app.modules.activity import models as _activity  # noqa: F401
    from app.modules.assistant import models as _assistant  # noqa: F401
    from app.modules.auth import models as _auth  # noqa: F401
    from app.modules.calendar import models as _calendar  # noqa: F401
    from app.modules.finance import models as _finance  # noqa: F401
    from app.modules.fitness import models as _fitness  # noqa: F401
    from app.modules.goalpilot import models as _goalpilot  # noqa: F401
    from app.modules.goals import models as _goals  # noqa: F401
    from app.modules.habits import models as _habits  # noqa: F401
    from app.modules.insights import models as _insights  # noqa: F401
    from app.modules.integrations import models as _integrations  # noqa: F401
    from app.modules.journal import models as _journal  # noqa: F401
    from app.modules.knowledge import models as _knowledge  # noqa: F401
    from app.modules.learning import models as _learning  # noqa: F401
    from app.modules.notes import models as _notes  # noqa: F401
    from app.modules.notifications import models as _notifications  # noqa: F401
    from app.modules.planner import models as _planner  # noqa: F401
    from app.modules.projects import models as _projects  # noqa: F401
    from app.modules.sessions import models as _sessions  # noqa: F401
    from app.modules.system import models as _system  # noqa: F401
    from app.modules.tasks import models as _tasks  # noqa: F401
    from app.modules.users import models as _users  # noqa: F401
