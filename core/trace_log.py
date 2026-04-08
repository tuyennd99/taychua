"""
Flash Trace Log Monitor for Flash Player Game Assistant.
Configures Flash Player to output trace() statements to a log file,
then monitors that file in real-time.

Flash Player supports debug logging via mm.cfg:
  - TraceOutputFileEnable=1  → enables trace() output
  - ErrorReportingEnable=1   → enables error logging
  - TraceOutputFileName=...  → custom log path (optional)

Log file location:
  %APPDATA%/Macromedia/Flash Player/Logs/flashlog.txt
"""

import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, List, Optional

from utils.logger import get_logger

logger = get_logger("TraceLog")

# Default paths
MM_CFG_PATH = os.path.expandvars(r"%USERPROFILE%\mm.cfg")
FLASH_LOG_DIR = os.path.expandvars(
    r"%APPDATA%\Macromedia\Flash Player\Logs"
)
FLASH_LOG_PATH = os.path.join(FLASH_LOG_DIR, "flashlog.txt")

# mm.cfg content to enable trace logging
MM_CFG_CONTENT = """\
ErrorReportingEnable=1
TraceOutputFileEnable=1
MaxWarnings=0
"""


@dataclass
class TraceEntry:
    """A single trace log entry."""
    timestamp: datetime
    line_number: int
    message: str
    category: str = "trace"  # 'trace', 'error', 'warning', 'event'

    def __repr__(self) -> str:
        ts = self.timestamp.strftime("%H:%M:%S")
        return f"[{ts}] [{self.category}] {self.message}"


class TraceLogMonitor:
    """
    Monitors Flash Player trace log output in real-time.

    Flash Player writes trace() output to flashlog.txt when configured
    via mm.cfg. This class:
    1. Creates/updates mm.cfg to enable logging
    2. Monitors flashlog.txt for new lines
    3. Parses and categorizes log entries
    4. Calls user callbacks on new entries

    Usage:
        monitor = TraceLogMonitor()
        monitor.setup_mm_cfg()  # Enable Flash trace logging

        # Start monitoring with callback
        monitor.start(callback=lambda entry: print(entry))

        # ... game runs, trace() output appears ...

        monitor.stop()
    """

    # Keywords for categorizing trace entries
    ERROR_KEYWORDS = {
        "error", "exception", "failed", "null", "undefined",
        "typeerror", "referenceerror", "rangeerror",
    }
    WARNING_KEYWORDS = {
        "warning", "warn", "deprecated", "timeout",
    }
    EVENT_KEYWORDS = {
        "click", "press", "release", "enter", "exit", "load",
        "complete", "start", "stop", "event", "dispatch",
        "listener", "handler", "trigger", "fire",
    }

    def __init__(
        self,
        log_path: Optional[str] = None,
        mm_cfg_path: Optional[str] = None,
    ):
        self.log_path = log_path or FLASH_LOG_PATH
        self.mm_cfg_path = mm_cfg_path or MM_CFG_PATH
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._callback: Optional[Callable[[TraceEntry], None]] = None
        self._last_position = 0
        self._line_count = 0
        self._entries: List[TraceEntry] = []
        self._filters: List[str] = []  # Filter keywords
        self._max_entries = 5000  # Keep last N entries in memory

        logger.info("TraceLogMonitor initialized [log=%s]", self.log_path)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def entry_count(self) -> int:
        return len(self._entries)

    @property
    def entries(self) -> List[TraceEntry]:
        return list(self._entries)

    def setup_mm_cfg(self, custom_log_path: Optional[str] = None) -> bool:
        """
        Create or update mm.cfg to enable Flash Player trace logging.
        Must be called before starting Flash Player.

        Args:
            custom_log_path: Optional custom path for trace output file.

        Returns:
            True if mm.cfg was created/updated successfully.
        """
        try:
            content = MM_CFG_CONTENT
            if custom_log_path:
                content += f"TraceOutputFileName={custom_log_path}\n"
                self.log_path = custom_log_path

            # Check if mm.cfg already exists with correct settings
            if os.path.exists(self.mm_cfg_path):
                with open(self.mm_cfg_path, "r", encoding="utf-8") as f:
                    existing = f.read()
                if "TraceOutputFileEnable=1" in existing:
                    logger.info("mm.cfg already configured for trace logging.")
                    return True

                # Append our settings
                logger.info("Updating existing mm.cfg...")
                with open(self.mm_cfg_path, "a", encoding="utf-8") as f:
                    f.write("\n# Added by Flash Game Assistant\n")
                    f.write(content)
            else:
                logger.info("Creating mm.cfg at %s", self.mm_cfg_path)
                with open(self.mm_cfg_path, "w", encoding="utf-8") as f:
                    f.write("# Flash Player Configuration\n")
                    f.write("# Created by Flash Game Assistant\n")
                    f.write(content)

            # Ensure log directory exists
            log_dir = os.path.dirname(self.log_path)
            os.makedirs(log_dir, exist_ok=True)

            logger.info(
                "mm.cfg configured. Restart Flash Player for changes "
                "to take effect."
            )
            return True

        except OSError as e:
            logger.error("Failed to create mm.cfg: %s", e)
            return False

    def check_mm_cfg(self) -> dict:
        """
        Check current mm.cfg status and settings.

        Returns:
            Dict with status information.
        """
        info = {
            "mm_cfg_exists": os.path.exists(self.mm_cfg_path),
            "mm_cfg_path": self.mm_cfg_path,
            "trace_enabled": False,
            "error_reporting": False,
            "log_path": self.log_path,
            "log_exists": os.path.exists(self.log_path),
            "log_size": 0,
        }

        if info["mm_cfg_exists"]:
            try:
                with open(self.mm_cfg_path, "r", encoding="utf-8") as f:
                    content = f.read()
                info["trace_enabled"] = "TraceOutputFileEnable=1" in content
                info["error_reporting"] = "ErrorReportingEnable=1" in content
            except OSError:
                pass

        if info["log_exists"]:
            try:
                info["log_size"] = os.path.getsize(self.log_path)
            except OSError:
                pass

        return info

    def start(
        self,
        callback: Optional[Callable[[TraceEntry], None]] = None,
        poll_interval: float = 0.5,
    ) -> None:
        """
        Start monitoring the trace log file.

        Args:
            callback: Called for each new trace entry.
            poll_interval: Seconds between file checks.
        """
        if self._running:
            logger.warning("Monitor already running.")
            return

        self._callback = callback
        self._running = True

        # Start from end of existing file
        if os.path.exists(self.log_path):
            try:
                self._last_position = os.path.getsize(self.log_path)
            except OSError:
                self._last_position = 0
        else:
            self._last_position = 0

        self._thread = threading.Thread(
            target=self._monitor_loop,
            args=(poll_interval,),
            daemon=True,
        )
        self._thread.start()
        logger.info(
            "Trace log monitoring started [interval=%.1fs]", poll_interval
        )

    def stop(self) -> None:
        """Stop monitoring the trace log file."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        logger.info("Trace log monitoring stopped.")

    def clear(self) -> None:
        """Clear all captured entries."""
        self._entries.clear()
        self._line_count = 0

    def clear_log_file(self) -> bool:
        """
        Clear the Flash trace log file.
        Useful before starting a new game session.
        """
        try:
            with open(self.log_path, "w", encoding="utf-8") as f:
                f.write("")
            self._last_position = 0
            self._line_count = 0
            logger.info("Trace log file cleared.")
            return True
        except OSError as e:
            logger.error("Failed to clear log file: %s", e)
            return False

    def set_filters(self, keywords: List[str]) -> None:
        """
        Set filter keywords. Only entries containing these keywords
        will be captured. Empty list = capture all.
        """
        self._filters = [kw.lower() for kw in keywords]
        logger.debug("Filters set: %s", self._filters)

    def get_filtered_entries(
        self,
        category: Optional[str] = None,
        keyword: Optional[str] = None,
        limit: int = 100,
    ) -> List[TraceEntry]:
        """
        Get entries filtered by category or keyword.

        Args:
            category: Filter by category ('trace', 'error', 'event', etc.)
            keyword: Filter by keyword in message.
            limit: Max entries to return.

        Returns:
            Filtered list of TraceEntry.
        """
        result = self._entries

        if category:
            result = [e for e in result if e.category == category]

        if keyword:
            kw = keyword.lower()
            result = [e for e in result if kw in e.message.lower()]

        return result[-limit:]

    def _monitor_loop(self, poll_interval: float) -> None:
        """Main monitoring loop running in background thread."""
        while self._running:
            try:
                self._check_for_new_lines()
            except Exception as e:
                logger.debug("Monitor error (will retry): %s", e)

            time.sleep(poll_interval)

    def _check_for_new_lines(self) -> None:
        """Check the log file for new content."""
        if not os.path.exists(self.log_path):
            return

        try:
            file_size = os.path.getsize(self.log_path)
        except OSError:
            return

        # File was truncated / rotated
        if file_size < self._last_position:
            self._last_position = 0

        # No new data
        if file_size <= self._last_position:
            return

        try:
            with open(self.log_path, "r", encoding="utf-8",
                       errors="replace") as f:
                f.seek(self._last_position)
                new_content = f.read()
                self._last_position = f.tell()
        except OSError:
            return

        if not new_content.strip():
            return

        # Process new lines
        for line in new_content.splitlines():
            line = line.strip()
            if not line:
                continue

            self._line_count += 1

            # Apply filters
            if self._filters:
                lower_line = line.lower()
                if not any(kw in lower_line for kw in self._filters):
                    continue

            # Categorize the entry
            category = self._categorize(line)

            entry = TraceEntry(
                timestamp=datetime.now(),
                line_number=self._line_count,
                message=line,
                category=category,
            )

            # Store entry (trim if exceeding max)
            self._entries.append(entry)
            if len(self._entries) > self._max_entries:
                self._entries = self._entries[-self._max_entries:]

            # Call user callback
            if self._callback:
                try:
                    self._callback(entry)
                except Exception as e:
                    logger.debug("Callback error: %s", e)

    def _categorize(self, message: str) -> str:
        """Categorize a trace message based on keywords."""
        lower = message.lower()

        if any(kw in lower for kw in self.ERROR_KEYWORDS):
            return "error"
        if any(kw in lower for kw in self.WARNING_KEYWORDS):
            return "warning"
        if any(kw in lower for kw in self.EVENT_KEYWORDS):
            return "event"
        return "trace"

    def format_entries(
        self, entries: Optional[List[TraceEntry]] = None,
        max_lines: int = 200,
    ) -> str:
        """Format entries into readable text."""
        target = entries or self._entries[-max_lines:]
        if not target:
            return "(no trace entries captured)"

        lines = []
        for entry in target[-max_lines:]:
            ts = entry.timestamp.strftime("%H:%M:%S.%f")[:-3]
            tag = entry.category.upper()[:5].ljust(5)
            lines.append(f"[{ts}] [{tag}] {entry.message}")

        return "\n".join(lines)
