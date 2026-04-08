"""
Window Manager for Flash Player Game Assistant.
Detects and manages the Adobe Flash Player window using Win32 API.
"""

import ctypes
import ctypes.wintypes
import time
from dataclasses import dataclass
from typing import Optional, List

import win32gui
import win32process
import win32con
import win32api
import psutil

from utils.logger import get_logger

logger = get_logger("WindowManager")


@dataclass
class WindowInfo:
    """Information about a detected window."""

    hwnd: int
    title: str
    pid: int
    x: int
    y: int
    width: int
    height: int

    @property
    def rect(self) -> tuple:
        """Return (x, y, width, height) tuple."""
        return (self.x, self.y, self.width, self.height)

    @property
    def client_rect(self) -> tuple:
        """Return (left, top, right, bottom) for screen capture."""
        return (self.x, self.y, self.x + self.width, self.y + self.height)


class WindowManager:
    """
    Manages Flash Player window detection and tracking.
    Uses Win32 API to find, focus, and monitor the game window.
    """

    def __init__(self, process_name: str = "flash.exe",
                 title_keyword: str = "Adobe Flash Player"):
        self.process_name = process_name.lower()
        self.title_keyword = title_keyword
        self._window: Optional[WindowInfo] = None
        logger.info(
            "WindowManager init [process=%s, keyword=%s]",
            process_name, title_keyword,
        )

    @property
    def window(self) -> Optional[WindowInfo]:
        """Get current tracked window info."""
        return self._window

    @property
    def is_active(self) -> bool:
        """Check if the tracked window is still valid and visible."""
        if not self._window:
            return False
        try:
            return win32gui.IsWindow(self._window.hwnd) and \
                   win32gui.IsWindowVisible(self._window.hwnd)
        except Exception:
            return False

    def find_window(self) -> Optional[WindowInfo]:
        """
        Find the Flash Player window.
        Searches by process name first, then by window title keyword.

        Returns:
            WindowInfo if found, None otherwise.
        """
        # Strategy 1: Find by process name
        window = self._find_by_process()
        if window:
            self._window = window
            logger.info(
                "Found Flash Player window: '%s' [PID=%d, %dx%d]",
                window.title, window.pid, window.width, window.height,
            )
            return window

        # Strategy 2: Find by window title keyword
        window = self._find_by_title()
        if window:
            self._window = window
            logger.info(
                "Found window by title: '%s' [PID=%d, %dx%d]",
                window.title, window.pid, window.width, window.height,
            )
            return window

        logger.warning("Flash Player window not found.")
        return None

    def _find_by_process(self) -> Optional[WindowInfo]:
        """Find window by matching process name."""
        target_pids = set()

        # Get all PIDs matching the process name
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if proc.info["name"] and \
                   proc.info["name"].lower() == self.process_name:
                    target_pids.add(proc.info["pid"])
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        if not target_pids:
            return None

        # Find windows belonging to those PIDs
        results: List[WindowInfo] = []

        def enum_callback(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return True
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if pid in target_pids:
                    title = win32gui.GetWindowText(hwnd)
                    if title:  # Skip windows without titles
                        rect = win32gui.GetWindowRect(hwnd)
                        w = rect[2] - rect[0]
                        h = rect[3] - rect[1]
                        if w > 50 and h > 50:  # Skip tiny windows
                            results.append(WindowInfo(
                                hwnd=hwnd, title=title, pid=pid,
                                x=rect[0], y=rect[1], width=w, height=h,
                            ))
            except Exception:
                pass
            return True

        win32gui.EnumWindows(enum_callback, None)

        # Return the largest window (most likely the main game window)
        if results:
            return max(results, key=lambda w: w.width * w.height)
        return None

    def _find_by_title(self) -> Optional[WindowInfo]:
        """Find window by matching title keyword."""
        results: List[WindowInfo] = []

        def enum_callback(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd)
            if self.title_keyword.lower() in title.lower():
                try:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    rect = win32gui.GetWindowRect(hwnd)
                    w = rect[2] - rect[0]
                    h = rect[3] - rect[1]
                    if w > 50 and h > 50:
                        results.append(WindowInfo(
                            hwnd=hwnd, title=title, pid=pid,
                            x=rect[0], y=rect[1], width=w, height=h,
                        ))
                except Exception:
                    pass
            return True

        win32gui.EnumWindows(enum_callback, None)

        if results:
            return max(results, key=lambda w: w.width * w.height)
        return None

    def refresh_position(self) -> Optional[WindowInfo]:
        """Update the tracked window's position and size."""
        if not self._window or not self.is_active:
            return self.find_window()

        try:
            rect = win32gui.GetWindowRect(self._window.hwnd)
            self._window.x = rect[0]
            self._window.y = rect[1]
            self._window.width = rect[2] - rect[0]
            self._window.height = rect[3] - rect[1]
            self._window.title = win32gui.GetWindowText(self._window.hwnd)
            return self._window
        except Exception as e:
            logger.warning("Failed to refresh window position: %s", e)
            self._window = None
            return None

    def bring_to_front(self) -> bool:
        """Bring the Flash Player window to the foreground."""
        if not self._window or not self.is_active:
            logger.warning("No active window to bring to front.")
            return False

        try:
            hwnd = self._window.hwnd
            # Restore if minimized
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)

            # Bring to foreground
            win32gui.SetForegroundWindow(hwnd)
            time.sleep(0.1)
            logger.debug("Window brought to foreground.")
            return True
        except Exception as e:
            logger.error("Failed to bring window to front: %s", e)
            return False

    def get_client_area(self) -> Optional[tuple]:
        """
        Get the client area rectangle (game content area, excluding
        title bar and borders).

        Returns:
            (x, y, width, height) of client area in screen coords.
        """
        if not self._window or not self.is_active:
            return None

        try:
            # Get client rect (relative to window)
            client_rect = win32gui.GetClientRect(self._window.hwnd)
            # Convert to screen coordinates
            point = win32gui.ClientToScreen(self._window.hwnd, (0, 0))
            client_w = client_rect[2] - client_rect[0]
            client_h = client_rect[3] - client_rect[1]
            return (point[0], point[1], client_w, client_h)
        except Exception as e:
            logger.error("Failed to get client area: %s", e)
            return None

    def get_pid(self) -> Optional[int]:
        """Get the PID of the tracked Flash Player process."""
        if self._window:
            return self._window.pid
        return None
