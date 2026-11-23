from enum import StrEnum


class Theme(StrEnum):
    system = "system"
    light = "light"
    dark = "dark"


class AvailabilityPurpose(StrEnum):
    deep_work = "deep_work"
    study = "study"
    general = "general"


class GoalHorizon(StrEnum):
    life = "life"
    annual = "annual"
    quarterly = "quarterly"
    monthly = "monthly"
    weekly = "weekly"
    daily = "daily"


class GoalStatus(StrEnum):
    draft = "draft"
    active = "active"
    paused = "paused"
    completed = "completed"
    abandoned = "abandoned"


class Priority(StrEnum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"


class ProgressMode(StrEnum):
    tasks = "tasks"
    manual = "manual"
    metric = "metric"


class Source(StrEnum):
    user = "user"
    ai = "ai"
    import_ = "import"


class MilestoneStatus(StrEnum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    skipped = "skipped"


class TaskStatus(StrEnum):
    backlog = "backlog"
    todo = "todo"
    in_progress = "in_progress"
    blocked = "blocked"
    completed = "completed"
    archived = "archived"


class TaskKind(StrEnum):
    task = "task"
    bug = "bug"


class NoteKind(StrEnum):
    quick = "quick"
    technical = "technical"
    math = "math"
    paper = "paper"
    book = "book"
    idea = "idea"
    snippet = "snippet"
    link = "link"
    engineering = "engineering"


class ProjectStatus(StrEnum):
    idea = "idea"
    active = "active"
    paused = "paused"
    shipped = "shipped"
    archived = "archived"


class Energy(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"


class EventKind(StrEnum):
    event = "event"
    work_block = "work_block"


class Flexibility(StrEnum):
    fixed = "fixed"
    flexible = "flexible"


class EventSource(StrEnum):
    user = "user"
    goalpilot = "goalpilot"
    import_ = "import"
    google = "google"


class SessionStatus(StrEnum):
    planned = "planned"
    in_progress = "in_progress"
    completed = "completed"
    partial = "partial"
    missed = "missed"
    skipped = "skipped"


class ActivityAction(StrEnum):
    created = "created"
    updated = "updated"
    status_changed = "status_changed"
    deleted = "deleted"
    restored = "restored"


class Actor(StrEnum):
    user = "user"
    ai = "ai"
    system = "system"


class EditScope(StrEnum):
    this = "this"
    following = "following"
    all = "all"
