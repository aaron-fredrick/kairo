import logging
import re
import sys

import structlog
from structlog.typing import EventDict, WrappedLogger

_TOKEN_IN_URL = re.compile(r"(token=)[^&\s\"]+")


def _hide_tokens(_logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
    """Browsers can only send a WebSocket's token in its address, which the server logs."""
    event_dict["event"] = _TOKEN_IN_URL.sub(r"\1[hidden]", str(event_dict.get("event", "")))
    return event_dict


def configure_logging(level: str, as_json: bool) -> None:
    """Send Kairo's and the libraries' logs through one format."""
    shared = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    renderers = (
        [structlog.processors.format_exc_info, structlog.processors.JSONRenderer()]
        if as_json
        else [structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())]
    )
    handler = logging.StreamHandler()
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                _hide_tokens,
                *renderers,
            ],
        )
    )
    logging.basicConfig(handlers=[handler], level=level.upper(), force=True)

    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
    # Metrics cover this, and a line per request would bury what matters.
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
