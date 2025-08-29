import logging
import sys
import json
import os
from datetime import datetime
from typing import Dict, Any, Optional


class EmojiFormatter(logging.Formatter):
    """Formatter that adds emojis to log levels"""

    EMOJI_MAP = {
        'DEBUG': '🔍',
        'INFO': 'ℹ️',
        'WARNING': '⚠️',
        'ERROR': '❌',
        'CRITICAL': '🚨'
    }

    def format(self, record):
        # Add emoji to the level name
        original_levelname = record.levelname
        emoji = self.EMOJI_MAP.get(original_levelname, '📝')
        record.levelname = f"{emoji} {original_levelname}"

        # Use the parent formatter
        return super().format(record)


class JSONFormatter(logging.Formatter):
    """JSON structured logging formatter"""

    def format(self, record):
        log_entry = {
            'timestamp': datetime.utcnow().isoformat() + 'Z',
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno
        }

        # Add any extra fields from the record
        if hasattr(record, 'extra_fields'):
            log_entry.update(record.extra_fields)

        # Handle exception info
        if record.exc_info:
            log_entry['exception'] = self.formatException(record.exc_info)

        return json.dumps(log_entry, default=str)


class StructuredLogger:
    """Enhanced logger that supports both emoji and JSON logging"""

    def __init__(self, name: str, log_to_file: bool = False, json_logs: bool = False):
        self.name = name
        self.logger = logging.getLogger(name)
        self.json_logs = json_logs

        # Prevent duplicate handlers
        if self.logger.handlers:
            return

        self.logger.setLevel(logging.INFO)

        # Console handler with emoji formatter
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(EmojiFormatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
        self.logger.addHandler(console_handler)

        # Optional file handler with JSON formatter
        if log_to_file:
            log_dir = "logs"
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, f"{name}.log")

            file_handler = logging.FileHandler(log_file)
            if json_logs:
                file_handler.setFormatter(JSONFormatter())
            else:
                file_handler.setFormatter(logging.Formatter(
                    "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
                ))
            self.logger.addHandler(file_handler)

    def _log_with_extra(self, level: str, message: str, extra: Optional[Dict[str, Any]] = None):
        """Log with extra structured data"""
        if extra:
            # Create a LogRecord with extra fields
            record = logging.LogRecord(
                name=self.name,
                level=getattr(logging, level),
                pathname="",
                lineno=0,
                msg=message,
                args=(),
                exc_info=None
            )
            record.extra_fields = extra
            self.logger.handle(record)
        else:
            getattr(self.logger, level.lower())(message)

    def debug(self, message: str, extra: Optional[Dict[str, Any]] = None):
        self._log_with_extra('DEBUG', message, extra)

    def info(self, message: str, extra: Optional[Dict[str, Any]] = None):
        self._log_with_extra('INFO', message, extra)

    def warning(self, message: str, extra: Optional[Dict[str, Any]] = None):
        self._log_with_extra('WARNING', message, extra)

    def error(self, message: str, extra: Optional[Dict[str, Any]] = None):
        self._log_with_extra('ERROR', message, extra)

    def critical(self, message: str, extra: Optional[Dict[str, Any]] = None):
        self._log_with_extra('CRITICAL', message, extra)

    def log_pipeline_event(self, event: str, details: Dict[str, Any]):
        """Log structured pipeline events for analytics"""
        self.info(f"📊 {event}", extra={
            'event_type': 'pipeline_event',
            'event_name': event,
            **details
        })

    def log_performance_metric(self, operation: str, duration: float, success: bool = True):
        """Log performance metrics"""
        self.info(f"⚡ {operation} completed in {duration:.2f}s", extra={
            'event_type': 'performance',
            'operation': operation,
            'duration_seconds': duration,
            'success': success
        })

    def log_error_with_context(self, error: str, context: Dict[str, Any]):
        """Log errors with full context"""
        self.error(f"💥 {error}", extra={
            'event_type': 'error',
            'error_message': error,
            **context
        })


# Global logger instances for easy access
_loggers = {}


def get_logger(name: str, log_to_file: bool = False, json_logs: bool = False) -> StructuredLogger:
    """
    Get or create a structured logger instance

    Args:
        name: Logger name
        log_to_file: Whether to also log to file
        json_logs: Whether to use JSON format for file logs

    Returns:
        StructuredLogger instance
    """
    if name not in _loggers:
        _loggers[name] = StructuredLogger(name, log_to_file, json_logs)

    return _loggers[name]


# Backward compatibility function
def get_legacy_logger(name: str):
    """Get a legacy logger for backward compatibility"""
    structured_logger = get_logger(name)
    # Return the underlying logger for code expecting standard logging.Logger
    return structured_logger.logger
