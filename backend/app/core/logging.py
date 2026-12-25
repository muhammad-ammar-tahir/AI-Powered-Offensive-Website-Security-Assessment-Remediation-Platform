import logging
import sys

import structlog


def configure_logging(app_env: str) -> None:
    """Configure structlog with JSON output in production and pretty console in development."""
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    renderer: structlog.types.Processor = (
        structlog.processors.JSONRenderer()
        if app_env.lower() == "production"
        else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)
    logging.getLogger("uvicorn.access").addFilter(EvidenceAccessFilter())


def evidence_path(path: str) -> bool:
    return any(
        segment in path.split("/")
        for segment in (
            "audit-logs",
            "reports",
            "retest",
            "remediation-tasks",
            "report-imports",
            "evidence",
            "findings",
            "finding-groups",
            "ai",
        )
    )


class EvidenceAccessFilter(logging.Filter):
    """Uvicorn logs raw request targets, including rejected IDs and query strings."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) == 5:
            peer, method, target, protocol, status = record.args
            path = str(target).partition("?")[0]
            record.args = peer, method, path, protocol, status
            if evidence_path(path):
                record.args = (
                    "[withheld]",
                    method,
                    "/api/v1/projects/[evidence]",
                    protocol,
                    status,
                )
        return True
