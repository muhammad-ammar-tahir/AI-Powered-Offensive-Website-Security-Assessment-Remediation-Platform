import enum


class UserRole(enum.StrEnum):
    HEAD = "head"
    DEVELOPER = "developer"


class ProjectStatus(enum.StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    ARCHIVED = "archived"


class ScanStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    ABORTED = "aborted"


class ScanDepth(enum.StrEnum):
    BLACKBOX = "blackbox"
    DEEP = "deep"


class ScanExecutionMode(enum.StrEnum):
    ORCHESTRATION_TEST = "orchestration_test"
    SIMULATION = "simulation"
    REAL = "real"


class ScanProfileName(enum.StrEnum):
    PASSIVE = "passive"
    ACTIVE = "active"
    CUSTOM = "custom"


class Severity(enum.StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Confidence(enum.StrEnum):
    CONFIRMED = "confirmed"
    POTENTIAL = "potential"
    INFORMATIONAL = "informational"


class FindingStatus(enum.StrEnum):
    OPEN = "open"
    FIXED = "fixed"
    ACCEPTED_RISK = "accepted_risk"
    REGRESSED = "regressed"


class ReportType(enum.StrEnum):
    EXECUTIVE = "executive"
    TECHNICAL = "technical"


class AuditResult(enum.StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
