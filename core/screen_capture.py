"""
Screen Capture module for Flash Player Game Assistant.
Captures game window screenshots and supports template matching.
"""

import os
import time
from datetime import datetime
from typing import Optional, Tuple, List

import cv2
import numpy as np
import mss
import mss.tools
from PIL import Image

from core.window_manager import WindowManager, WindowInfo
from utils.logger import get_logger

logger = get_logger("ScreenCapture")


class ScreenCapture:
    """
    Captures screenshots of the Flash Player game window.
    Supports full window capture, region capture, and template matching.
    """

    def __init__(self, window_manager: WindowManager,
                 screenshot_dir: str = "screenshots"):
        self.wm = window_manager
        self.screenshot_dir = screenshot_dir
        self._sct = mss.mss()
        os.makedirs(screenshot_dir, exist_ok=True)
        logger.info("ScreenCapture init [dir=%s]", screenshot_dir)

    def capture_window(self, save: bool = False) -> Optional[np.ndarray]:
        """
        Capture the entire Flash Player window.

        Args:
            save: If True, save the screenshot to disk.

        Returns:
            numpy array (BGR format) of the screenshot, or None on failure.
        """
        area = self.wm.get_client_area()
        if not area:
            logger.warning("Cannot capture: no active window.")
            return None

        x, y, w, h = area
        return self._capture_region(x, y, w, h, save=save)

    def capture_region(
        self, rel_x: int, rel_y: int, width: int, height: int,
        save: bool = False,
    ) -> Optional[np.ndarray]:
        """
        Capture a specific region relative to the game window.

        Args:
            rel_x: X offset from window's client area left.
            rel_y: Y offset from window's client area top.
            width: Region width.
            height: Region height.
            save: If True, save the screenshot to disk.

        Returns:
            numpy array (BGR format) of the captured region.
        """
        area = self.wm.get_client_area()
        if not area:
            logger.warning("Cannot capture region: no active window.")
            return None

        abs_x = area[0] + rel_x
        abs_y = area[1] + rel_y
        return self._capture_region(abs_x, abs_y, width, height, save=save)

    def _capture_region(
        self, x: int, y: int, w: int, h: int, save: bool = False
    ) -> Optional[np.ndarray]:
        """
        Internal: capture a screen region by absolute coordinates.
        """
        try:
            monitor = {"top": y, "left": x, "width": w, "height": h}
            sct_img = self._sct.grab(monitor)

            # Convert to numpy BGR array (OpenCV format)
            img = np.array(sct_img)
            img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

            if save:
                self._save_image(img)

            logger.debug("Captured region [%d, %d, %dx%d]", x, y, w, h)
            return img
        except Exception as e:
            logger.error("Screen capture failed: %s", e)
            return None

    def _save_image(self, img: np.ndarray, prefix: str = "capture") -> str:
        """Save image to screenshot directory with timestamp."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"{prefix}_{timestamp}.png"
        filepath = os.path.join(self.screenshot_dir, filename)
        cv2.imwrite(filepath, img)
        logger.info("Screenshot saved: %s", filepath)
        return filepath

    def find_template(
        self,
        template_path: str,
        threshold: float = 0.8,
        region: Optional[Tuple[int, int, int, int]] = None,
    ) -> Optional[Tuple[int, int, float]]:
        """
        Find a template image within the game window using template matching.

        Args:
            template_path: Path to the template image file.
            threshold: Match confidence threshold (0.0 to 1.0).
            region: Optional (rel_x, rel_y, width, height) to search within.

        Returns:
            (center_x, center_y, confidence) relative to window, or None.
        """
        if not os.path.exists(template_path):
            logger.error("Template file not found: %s", template_path)
            return None

        # Capture search area
        if region:
            screen = self.capture_region(*region)
        else:
            screen = self.capture_window()

        if screen is None:
            return None

        template = cv2.imread(template_path)
        if template is None:
            logger.error("Failed to load template: %s", template_path)
            return None

        # Convert both to grayscale for better matching
        screen_gray = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
        template_gray = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)

        # Template matching
        result = cv2.matchTemplate(
            screen_gray, template_gray, cv2.TM_CCOEFF_NORMED
        )
        _, max_val, _, max_loc = cv2.minMaxLoc(result)

        if max_val >= threshold:
            th, tw = template_gray.shape[:2]
            center_x = max_loc[0] + tw // 2
            center_y = max_loc[1] + th // 2

            # Adjust for region offset
            if region:
                center_x += region[0]
                center_y += region[1]

            logger.info(
                "Template found at (%d, %d) [confidence=%.2f]",
                center_x, center_y, max_val,
            )
            return (center_x, center_y, max_val)

        logger.debug(
            "Template not found [best=%.2f, threshold=%.2f]",
            max_val, threshold,
        )
        return None

    def find_all_templates(
        self,
        template_path: str,
        threshold: float = 0.8,
        region: Optional[Tuple[int, int, int, int]] = None,
    ) -> List[Tuple[int, int, float]]:
        """
        Find all occurrences of a template in the game window.

        Returns:
            List of (center_x, center_y, confidence) tuples.
        """
        if not os.path.exists(template_path):
            logger.error("Template file not found: %s", template_path)
            return []

        if region:
            screen = self.capture_region(*region)
        else:
            screen = self.capture_window()

        if screen is None:
            return []

        template = cv2.imread(template_path)
        if template is None:
            return []

        screen_gray = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
        template_gray = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)
        th, tw = template_gray.shape[:2]

        result = cv2.matchTemplate(
            screen_gray, template_gray, cv2.TM_CCOEFF_NORMED
        )

        locations = np.where(result >= threshold)
        matches = []

        for pt in zip(*locations[::-1]):
            cx = pt[0] + tw // 2
            cy = pt[1] + th // 2
            if region:
                cx += region[0]
                cy += region[1]
            confidence = result[pt[1], pt[0]]
            matches.append((cx, cy, float(confidence)))

        # Remove duplicates (within 10px)
        filtered = []
        for m in matches:
            is_dup = False
            for f in filtered:
                if abs(m[0] - f[0]) < 10 and abs(m[1] - f[1]) < 10:
                    is_dup = True
                    break
            if not is_dup:
                filtered.append(m)

        logger.info("Found %d template matches.", len(filtered))
        return filtered

    def close(self):
        """Release screen capture resources."""
        try:
            self._sct.close()
        except Exception:
            pass
