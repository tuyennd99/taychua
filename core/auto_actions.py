"""
Auto Actions module for Flash Player Game Assistant.
Provides auto clicker and auto key presser running on background threads.
"""

import random
import threading
import time
from typing import List, Optional

import keyboard

from core.input_simulator import InputSimulator
from utils.logger import get_logger

logger = get_logger("AutoActions")


class AutoClicker:
    """
    Automatic mouse clicker that runs on a background thread.
    Clicks at a specified position with random delay intervals.
    """

    def __init__(
        self,
        input_sim: InputSimulator,
        rel_x: int = 0,
        rel_y: int = 0,
        button: str = "left",
        delay_min: float = 0.08,
        delay_max: float = 0.15,
        emergency_key: str = "F12",
    ):
        self.input_sim = input_sim
        self.rel_x = rel_x
        self.rel_y = rel_y
        self.button = button
        self.delay_min = delay_min
        self.delay_max = delay_max
        self.emergency_key = emergency_key

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._click_count = 0
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def click_count(self) -> int:
        return self._click_count

    def start(self) -> None:
        """Start the auto clicker on a background thread."""
        if self._running:
            logger.warning("AutoClicker is already running.")
            return

        self._running = True
        self._click_count = 0
        self._thread = threading.Thread(
            target=self._click_loop, daemon=True, name="AutoClicker"
        )
        self._thread.start()
        logger.info(
            "AutoClicker started [pos=(%d,%d), button=%s, "
            "delay=%.2f-%.2fs]",
            self.rel_x, self.rel_y, self.button,
            self.delay_min, self.delay_max,
        )

    def stop(self) -> None:
        """Stop the auto clicker."""
        if not self._running:
            return
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
        logger.info(
            "AutoClicker stopped [total_clicks=%d]", self._click_count
        )

    def set_position(self, rel_x: int, rel_y: int) -> None:
        """Update click position while running."""
        with self._lock:
            self.rel_x = rel_x
            self.rel_y = rel_y
            logger.debug("AutoClicker position updated to (%d, %d)", rel_x, rel_y)

    def _click_loop(self) -> None:
        """Main loop: click with random delays until stopped."""
        while self._running:
            # Check emergency stop
            try:
                if keyboard.is_pressed(self.emergency_key):
                    logger.warning("Emergency stop triggered (AutoClicker)!")
                    self._running = False
                    break
            except Exception:
                pass

            with self._lock:
                x, y = self.rel_x, self.rel_y

            self.input_sim.click(x, y, button=self.button)
            self._click_count += 1

            # Random delay between clicks
            delay = random.uniform(self.delay_min, self.delay_max)
            time.sleep(delay)


class AutoKeyPresser:
    """
    Automatic key presser that runs on a background thread.
    Presses specified keys with random delay intervals.
    """

    def __init__(
        self,
        input_sim: InputSimulator,
        keys: Optional[List[str]] = None,
        delay_min: float = 0.05,
        delay_max: float = 0.12,
        emergency_key: str = "F12",
        mode: str = "sequence",  # "sequence" or "random"
    ):
        self.input_sim = input_sim
        self.keys = keys or ["space"]
        self.delay_min = delay_min
        self.delay_max = delay_max
        self.emergency_key = emergency_key
        self.mode = mode

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._press_count = 0

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def press_count(self) -> int:
        return self._press_count

    def start(self) -> None:
        """Start the auto key presser on a background thread."""
        if self._running:
            logger.warning("AutoKeyPresser is already running.")
            return

        self._running = True
        self._press_count = 0
        self._thread = threading.Thread(
            target=self._key_loop, daemon=True, name="AutoKeyPresser"
        )
        self._thread.start()
        logger.info(
            "AutoKeyPresser started [keys=%s, mode=%s, delay=%.2f-%.2fs]",
            self.keys, self.mode, self.delay_min, self.delay_max,
        )

    def stop(self) -> None:
        """Stop the auto key presser."""
        if not self._running:
            return
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
        logger.info(
            "AutoKeyPresser stopped [total_presses=%d]", self._press_count
        )

    def set_keys(self, keys: List[str]) -> None:
        """Update the key sequence."""
        self.keys = keys
        logger.debug("AutoKeyPresser keys updated: %s", keys)

    def _key_loop(self) -> None:
        """Main loop: press keys with random delays until stopped."""
        key_index = 0

        while self._running:
            # Check emergency stop
            try:
                if keyboard.is_pressed(self.emergency_key):
                    logger.warning("Emergency stop triggered (AutoKeyPresser)!")
                    self._running = False
                    break
            except Exception:
                pass

            if not self.keys:
                time.sleep(0.1)
                continue

            # Select next key
            if self.mode == "sequence":
                key = self.keys[key_index % len(self.keys)]
                key_index += 1
            else:  # random
                key = random.choice(self.keys)

            self.input_sim.press_key(key)
            self._press_count += 1

            # Random delay between key presses
            delay = random.uniform(self.delay_min, self.delay_max)
            time.sleep(delay)


class MacroRecorder:
    """
    Records and replays sequences of keyboard/mouse actions.
    Useful for creating custom action macros in games.
    """

    def __init__(self, input_sim: InputSimulator,
                 emergency_key: str = "F12"):
        self.input_sim = input_sim
        self.emergency_key = emergency_key
        self._actions: List[dict] = []
        self._running = False
        self._recording = False

    @property
    def action_count(self) -> int:
        return len(self._actions)

    def add_click(self, rel_x: int, rel_y: int, button: str = "left",
                  delay_after: float = 0.1) -> None:
        """Add a click action to the macro."""
        self._actions.append({
            "type": "click",
            "x": rel_x, "y": rel_y,
            "button": button,
            "delay": delay_after,
        })

    def add_key(self, key: str, delay_after: float = 0.1) -> None:
        """Add a key press action to the macro."""
        self._actions.append({
            "type": "key",
            "key": key,
            "delay": delay_after,
        })

    def add_wait(self, seconds: float) -> None:
        """Add a wait/pause action to the macro."""
        self._actions.append({
            "type": "wait",
            "delay": seconds,
        })

    def clear(self) -> None:
        """Clear all recorded actions."""
        self._actions.clear()
        logger.info("Macro cleared.")

    def play(self, repeat: int = 1) -> None:
        """
        Play the recorded macro.

        Args:
            repeat: Number of times to repeat the macro.
        """
        if not self._actions:
            logger.warning("No actions in macro to play.")
            return

        self._running = True
        logger.info(
            "Playing macro [actions=%d, repeat=%d]",
            len(self._actions), repeat,
        )

        for cycle in range(repeat):
            if not self._running:
                break

            for action in self._actions:
                if not self._running:
                    break

                # Check emergency stop
                try:
                    if keyboard.is_pressed(self.emergency_key):
                        logger.warning("Emergency stop (Macro)!")
                        self._running = False
                        break
                except Exception:
                    pass

                if action["type"] == "click":
                    self.input_sim.click(
                        action["x"], action["y"],
                        button=action.get("button", "left"),
                    )
                elif action["type"] == "key":
                    self.input_sim.press_key(action["key"])
                elif action["type"] == "wait":
                    pass  # delay handled below

                # Random jitter on delay
                delay = action.get("delay", 0.1)
                jitter = delay * 0.2  # ±20% variation
                time.sleep(delay + random.uniform(-jitter, jitter))

            logger.debug("Macro cycle %d/%d complete.", cycle + 1, repeat)

        self._running = False
        logger.info("Macro playback finished.")

    def stop(self) -> None:
        """Stop macro playback."""
        self._running = False
        logger.info("Macro playback stopped.")
