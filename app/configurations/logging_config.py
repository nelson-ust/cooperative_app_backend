import atexit
import concurrent.futures
import logging
import os
from datetime import datetime
from functools import wraps
from logging.handlers import TimedRotatingFileHandler
from typing import Callable, Optional

from app.configurations.config import settings


# =============================================================================
# LOG DIRECTORY SETUP
# =============================================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, settings.LOG_DIR)
os.makedirs(LOGS_DIR, exist_ok=True)


# =============================================================================
# LOGGER NAMES / DEFAULTS
# =============================================================================

DEFAULT_LOGGER_NAME = "cooperative_app_logger"
DEFAULT_LOG_LEVEL = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)

# Thread pool for async logging
log_executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)


# =============================================================================
# FORMATTERS
# =============================================================================

DEFAULT_LOG_FORMAT = (
    "%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s"
)
DEFAULT_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def _build_file_handler(
    logger_name: str,
    level: int = DEFAULT_LOG_LEVEL,
) -> TimedRotatingFileHandler:
    """
    Build a timed rotating file handler that rotates daily at midnight.
    """
    current_date = datetime.now().strftime("%Y-%m-%d")
    safe_logger_name = logger_name.replace(" ", "_").lower()

    log_filename = os.path.join(
        LOGS_DIR,
        f"{safe_logger_name}_{current_date}.log",
    )

    handler = TimedRotatingFileHandler(
        filename=log_filename,
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8",
    )
    handler.suffix = "%Y-%m-%d"
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(DEFAULT_LOG_FORMAT, DEFAULT_DATE_FORMAT))
    return handler


def _build_console_handler(level: int = DEFAULT_LOG_LEVEL) -> logging.StreamHandler:
    """
    Build a console log handler.
    """
    handler = logging.StreamHandler()
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(DEFAULT_LOG_FORMAT, DEFAULT_DATE_FORMAT))
    return handler


# =============================================================================
# LOGGER FACTORY
# =============================================================================

def setup_logger(
    logger_name: str = DEFAULT_LOGGER_NAME,
    level: int = DEFAULT_LOG_LEVEL,
    enable_console: bool = True,
    enable_file: bool = True,
) -> logging.Logger:
    """
    Create and configure a logger.

    Prevents duplicate handlers if called multiple times.
    """
    logger = logging.getLogger(logger_name)
    logger.setLevel(level)
    logger.propagate = False

    if logger.handlers:
        return logger

    if enable_file:
        logger.addHandler(_build_file_handler(logger_name=logger_name, level=level))

    if enable_console:
        logger.addHandler(_build_console_handler(level=level))

    return logger


# Create default application logger
logger = setup_logger()


# =============================================================================
# ROOT LOGGING SETUP
# =============================================================================

def configure_root_logging(level: Optional[int] = None) -> None:
    """
    Optionally configure the root logger for the application.
    """
    resolved_level = level or DEFAULT_LOG_LEVEL
    root_logger = logging.getLogger()
    root_logger.setLevel(resolved_level)

    if not root_logger.handlers:
        root_logger.addHandler(_build_console_handler(level=resolved_level))


# =============================================================================
# ASYNC LOG DECORATOR
# =============================================================================

def async_log(level: int) -> Callable:
    """
    Decorator that logs the return value of a function asynchronously.

    Example:
        @async_log(logging.INFO)
        def build_message():
            return "Something happened"
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            message = func(*args, **kwargs)
            log_executor.submit(logger.log, level, message)
            return message
        return wrapper
    return decorator


# =============================================================================
# DIRECT ASYNC HELPERS
# =============================================================================

def async_log_message(level: int, message: str, logger_name: str = DEFAULT_LOGGER_NAME) -> None:
    """
    Submit a plain log message asynchronously.
    """
    target_logger = logging.getLogger(logger_name)
    if not target_logger.handlers:
        target_logger = setup_logger(logger_name=logger_name)
    log_executor.submit(target_logger.log, level, message)


def async_info(message: str, logger_name: str = DEFAULT_LOGGER_NAME) -> None:
    async_log_message(logging.INFO, message, logger_name=logger_name)


def async_warning(message: str, logger_name: str = DEFAULT_LOGGER_NAME) -> None:
    async_log_message(logging.WARNING, message, logger_name=logger_name)


def async_error(message: str, logger_name: str = DEFAULT_LOGGER_NAME) -> None:
    async_log_message(logging.ERROR, message, logger_name=logger_name)


def async_exception(message: str, logger_name: str = DEFAULT_LOGGER_NAME) -> None:
    """
    Logs an exception message asynchronously.
    Note: this only logs the message. For full traceback, use logger.exception()
    in synchronous exception handling blocks where needed.
    """
    async_log_message(logging.ERROR, message, logger_name=logger_name)


# =============================================================================
# CLEAN SHUTDOWN
# =============================================================================

def shutdown_logging_executor() -> None:
    """
    Cleanly shut down the async logging executor on application exit.
    """
    try:
        log_executor.shutdown(wait=True, cancel_futures=False)
    except Exception:
        pass


atexit.register(shutdown_logging_executor)