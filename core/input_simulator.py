"""
Input Simulator for Flash Player Game Assistant.
Simulates keyboard/mouse input with random delays and dry-run support.
"""

import random
import time
from typing import Optional, Tuple

import pyautogui

from core.window_manager import WindowManager
from utils.logger import get_logger

logger = get_logger("InputSimulator")

# pyautogui safety settings
pyautogui.FAILSAFE = True  # Move mouse to corner to abort
pyautogui.PAUSE = 0.02  # Small default pause between actions


class InputSimulator:
    """
    Simulates keyboard and mouse input for the Flash Player window.
    All coordinates are relative to the game window's client area.
    Supports dry-run mode and random delays for natural behavior.
    """

    def __init__(
        self,
        window_manager: WindowManager,
        dry_run: bool = False,
        move_duration: float = 0.1,
        random_offset: int = 3,
    ):
        self.wm = window_manager
        self.dry_run = dry_run
        self.move_duration = move_duration
        self.random_offset = random_offset
        logger.info(
            "InputSimulator init [dry_run=%s, offset=%dpx]",
            dry_run, random_offset,
        )

    def _to_absolute(self, rel_x: int, rel_y: int) -> Optional[Tuple[int, int]]:
        """
        Convert window-relative coordinates to absolute screen coordinates.

        Args:
            rel_x: X relative to game client area.
            rel_y: Y relative to game client area.

        Returns:
            (abs_x, abs_y) or None if window not available.
        """
        area = self.wm.get_client_area()
        if not area:
            logger.warning("Cannot convert coords: no active window.")
            return None
        return (area[0] + rel_x, area[1] + rel_y)

    def _add_jitter(self, x: int, y: int) -> Tuple[int, int]:
        """Add small random offset to coordinates for natural behavior."""
        jx = x + random.randint(-self.random_offset, self.random_offset)
        jy = y + random.randint(-self.random_offset, self.random_offset)
        return (jx, jy)

    @staticmethod
    def _random_delay(min_s: float = 0.02, max_s: float = 0.06) -> None:
        """Sleep for a random duration between min and max seconds."""
        time.sleep(random.uniform(min_s, max_s))

    def click(
        self,
        rel_x: int,
        rel_y: int,
        button: str = "left",
        clicks: int = 1,
        delay_range: Tuple[float, float] = (0.02, 0.06),
    ) -> bool:
        """
        Click at a position relative to the game window.

        Args:
            rel_x: X relative to game client area.
            rel_y: Y relative to game client area.
            button: Mouse button ('left', 'right', 'middle').
            clicks: Number of clicks.
            delay_range: (min, max) random delay in seconds.

        Returns:
            True if successful, False otherwise.
        """
        abs_pos = self._to_absolute(rel_x, rel_y)
        if not abs_pos:
            return False

        ax, ay = self._add_jitter(*abs_pos)

        if self.dry_run:
            logger.info(
                "[DRY-RUN] Click %s at (%d, %d) [abs=(%d, %d)] x%d",
                button, rel_x, rel_y, ax, ay, clicks,
            )
            return True

        try:
            self._random_delay(*delay_range)
            pyautogui.click(
                x=ax, y=ay,
                button=button,
                clicks=clicks,
                interval=random.uniform(0.05, 0.1),
                _pause=False,
            )
            logger.debug(
                "Clicked %s at (%d, %d) [abs=(%d, %d)]",
                button, rel_x, rel_y, ax, ay,
            )
            return True
        except Exception as e:
            logger.error("Click failed: %s", e)
            return False

    def double_click(self, rel_x: int, rel_y: int,
                     button: str = "left") -> bool:
        """Double click at a position relative to the game window."""
        return self.click(rel_x, rel_y, button=button, clicks=2)

    def right_click(self, rel_x: int, rel_y: int) -> bool:
        """Right click at a position relative to the game window."""
        return self.click(rel_x, rel_y, button="right")

    def move_to(self, rel_x: int, rel_y: int,
                duration: Optional[float] = None) -> bool:
        """
        Move mouse to a position relative to the game window.

        Args:
            rel_x: X relative to game client area.
            rel_y: Y relative to game client area.
            duration: Movement duration in seconds (None = default).
        """
        abs_pos = self._to_absolute(rel_x, rel_y)
        if not abs_pos:
            return False

        ax, ay = self._add_jitter(*abs_pos)
        dur = duration if duration is not None else self.move_duration

        if self.dry_run:
            logger.info(
                "[DRY-RUN] Move to (%d, %d) [abs=(%d, %d)]",
                rel_x, rel_y, ax, ay,
            )
            return True

        try:
            pyautogui.moveTo(ax, ay, duration=dur, _pause=False)
            logger.debug("Moved to (%d, %d)", rel_x, rel_y)
            return True
        except Exception as e:
            logger.error("Move failed: %s", e)
            return False

    def press_key(self, key: str,
                  delay_range: Tuple[float, float] = (0.02, 0.06)) -> bool:
        """
        Press and release a keyboard key.

        Args:
            key: Key name (e.g., 'a', 'space', 'enter', 'up').
            delay_range: Random delay before pressing.
        """
        if self.dry_run:
            logger.info("[DRY-RUN] Press key: %s", key)
            return True

        try:
            self._random_delay(*delay_range)
            pyautogui.press(key, _pause=False)
            logger.debug("Pressed key: %s", key)
            return True
        except Exception as e:
            logger.error("Key press failed: %s", e)
            return False

    def key_down(self, key: str) -> bool:
        """Hold a key down."""
        if self.dry_run:
            logger.info("[DRY-RUN] Key down: %s", key)
            return True
        try:
            pyautogui.keyDown(key, _pause=False)
            logger.debug("Key down: %s", key)
            return True
        except Exception as e:
            logger.error("Key down failed: %s", e)
            return False

    def key_up(self, key: str) -> bool:
        """Release a held key."""
        if self.dry_run:
            logger.info("[DRY-RUN] Key up: %s", key)
            return True
        try:
            pyautogui.keyUp(key, _pause=False)
            logger.debug("Key up: %s", key)
            return True
        except Exception as e:
            logger.error("Key up failed: %s", e)
            return False

    def hotkey(self, *keys: str) -> bool:
        """
        Press a hotkey combination (e.g., hotkey('ctrl', 'a')).

        Args:
            keys: Key names in order.
        """
        if self.dry_run:
            logger.info("[DRY-RUN] Hotkey: %s", "+".join(keys))
            return True

        try:
            self._random_delay()
            pyautogui.hotkey(*keys, _pause=False)
            logger.debug("Hotkey: %s", "+".join(keys))
            return True
        except Exception as e:
            logger.error("Hotkey failed: %s", e)
            return False

    def type_text(self, text: str, interval: float = 0.05) -> bool:
        """
        Type a string of text character by character.

        Args:
            text: Text to type.
            interval: Time between characters.
        """
        if self.dry_run:
            logger.info("[DRY-RUN] Type text: '%s'", text[:50])
            return True

        try:
            pyautogui.typewrite(text, interval=interval, _pause=False)
            logger.debug("Typed text: '%s'", text[:50])
            return True
        except Exception as e:
            logger.error("Type text failed: %s", e)
            return False

    def drag(
        self,
        from_x: int, from_y: int,
        to_x: int, to_y: int,
        duration: float = 0.3,
        button: str = "left",
    ) -> bool:
        """
        Drag from one point to another (relative to game window).
        """
        from_abs = self._to_absolute(from_x, from_y)
        to_abs = self._to_absolute(to_x, to_y)
        if not from_abs or not to_abs:
            return False

        if self.dry_run:
            logger.info(
                "[DRY-RUN] Drag from (%d,%d) to (%d,%d)",
                from_x, from_y, to_x, to_y,
            )
            return True

        try:
            pyautogui.moveTo(*from_abs, duration=0.05, _pause=False)
            pyautogui.drag(
                to_abs[0] - from_abs[0],
                to_abs[1] - from_abs[1],
                duration=duration,
                button=button,
                _pause=False
            )
            logger.debug(
                "Dragged from (%d,%d) to (%d,%d)", from_x, from_y, to_x, to_y,
            )
            return True
        except Exception as e:
            logger.error("Drag failed: %s", e)
            return False
