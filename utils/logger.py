"""
Logging utility for Flash Player Game Assistant.
Provides console + file logging with rotation.
"""

import logging
import os
from logging.handlers import RotatingFileHandler
from typing import Optional


def setup_logger(
    name: str = "FlashAssistant",
    log_dir: str = "logs",
    log_level: str = "INFO",
    max_bytes: int = 5 * 1024 * 1024,  # 5MB
    backup_count: int = 3,
) -> logging.Logger:
    """
    Setup logger with console and file handlers.

    Args:
        name: Logger name.
        log_dir: Directory for log files.
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR).
        max_bytes: Max size per log file before rotation.
        backup_count: Number of backup log files to keep.

    Returns:
        Configured logger instance.
    """
    logger = logging.getLogger(name)

    # Avoid adding handlers multiple times
    if logger.handlers:
        return logger

    level = getattr(logging, log_level.upper(), logging.INFO)
    logger.setLevel(level)

    # Log format
    fmt = logging.Formatter(
        "[%(asctime)s] %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(fmt)
    logger.addHandler(console_handler)

    # File handler with rotation
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, f"{name.lower()}.log")
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    logger.info("Logger initialized [level=%s, file=%s]", log_level, log_file)
    return logger


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """
    Get a child logger from the main FlashAssistant logger.

    Args:
        name: Optional sub-logger name.

    Returns:
        Logger instance.
    """
    base = logging.getLogger("FlashAssistant")
    if name:
        return base.getChild(name)
    return base
