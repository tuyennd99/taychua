"""
Screen OCR module for Flash Player Game Assistant.
Reads text/numbers from specific regions of the game screen
using Tesseract OCR. Useful for reading HP bars, scores, ammo counts.

Requires Tesseract OCR installed separately:
  https://github.com/UB-Mannheim/tesseract/wiki
"""

import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from core.screen_capture import ScreenCapture
from utils.logger import get_logger

logger = get_logger("ScreenOCR")

# Try to import pytesseract, provide helpful error if missing
try:
    import pytesseract
    HAS_TESSERACT = True
except ImportError:
    HAS_TESSERACT = False
    logger.warning(
        "pytesseract not installed. Run: pip install pytesseract\n"
        "Also install Tesseract OCR: "
        "https://github.com/UB-Mannheim/tesseract/wiki"
    )


@dataclass
class OCRRegion:
    """
    Defines a screen region to read text from.

    Attributes:
        name: Friendly name for this region (e.g., 'HP', 'Score').
        x: X offset relative to game window client area.
        y: Y offset relative to game window client area.
        width: Region width in pixels.
        height: Region height in pixels.
        value_type: Expected type ('int', 'float', 'text').
        preprocess: Preprocessing mode ('default', 'dark', 'light', 'number').
    """
    name: str
    x: int
    y: int
    width: int
    height: int
    value_type: str = "text"  # 'int', 'float', 'text'
    preprocess: str = "default"  # 'default', 'dark', 'light', 'number'
    last_value: Any = None
    last_raw: str = ""


@dataclass
class OCRResult:
    """Result from reading a single OCR region."""
    region_name: str
    raw_text: str
    parsed_value: Any
    confidence: float
    timestamp: float


class ScreenOCR:
    """
    Reads text and numbers from game screen regions using OCR.

    Usage:
        ocr = ScreenOCR(screen_capture)

        # Define regions to monitor
        ocr.add_region("HP", x=50, y=10, width=80, height=25,
                       value_type="int", preprocess="light")
        ocr.add_region("Score", x=300, y=10, width=120, height=25,
                       value_type="int")

        # Read all regions
        results = ocr.read_all()
        for r in results:
            print(f"{r.region_name}: {r.parsed_value}")

        # Read a single region
        hp = ocr.read_region("HP")
    """

    # Tesseract config for different modes
    TESSERACT_CONFIGS = {
        "text": "--psm 7",  # Single line of text
        "number": "--psm 7 -c tessedit_char_whitelist=0123456789",
        "float": "--psm 7 -c tessedit_char_whitelist=0123456789.",
        "word": "--psm 8",  # Single word
    }

    def __init__(
        self,
        screen_capture: ScreenCapture,
        tesseract_path: Optional[str] = None,
        lang: str = "eng",
    ):
        self.screen_cap = screen_capture
        self.lang = lang
        self._regions: Dict[str, OCRRegion] = {}

        # Set Tesseract path if specified
        if tesseract_path and HAS_TESSERACT:
            pytesseract.pytesseract.tesseract_cmd = tesseract_path
        elif HAS_TESSERACT:
            # Try common Windows installation paths
            common_paths = [
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            ]
            for p in common_paths:
                if os.path.exists(p):
                    pytesseract.pytesseract.tesseract_cmd = p
                    break

        logger.info(
            "ScreenOCR initialized [tesseract=%s, lang=%s]",
            "available" if HAS_TESSERACT else "NOT FOUND", lang,
        )

    def add_region(
        self,
        name: str,
        x: int,
        y: int,
        width: int,
        height: int,
        value_type: str = "text",
        preprocess: str = "default",
    ) -> None:
        """
        Add a screen region to monitor.

        Args:
            name: Unique name for the region.
            x: X offset from game window left edge.
            y: Y offset from game window top edge.
            width: Width of region.
            height: Height of region.
            value_type: 'int', 'float', or 'text'.
            preprocess: Image preprocessing mode.
        """
        self._regions[name] = OCRRegion(
            name=name, x=x, y=y,
            width=width, height=height,
            value_type=value_type,
            preprocess=preprocess,
        )
        logger.info(
            "Added OCR region '%s' [(%d,%d) %dx%d, type=%s]",
            name, x, y, width, height, value_type,
        )

    def remove_region(self, name: str) -> None:
        """Remove a monitored region."""
        if name in self._regions:
            del self._regions[name]
            logger.debug("Removed OCR region '%s'", name)

    def clear_regions(self) -> None:
        """Remove all monitored regions."""
        self._regions.clear()

    def get_regions(self) -> List[OCRRegion]:
        """Get all registered regions."""
        return list(self._regions.values())

    def read_region(self, name: str) -> Optional[OCRResult]:
        """
        Read text from a specific named region.

        Args:
            name: Region name.

        Returns:
            OCRResult with parsed value, or None on failure.
        """
        if not HAS_TESSERACT:
            logger.error("Tesseract not available.")
            return None

        region = self._regions.get(name)
        if not region:
            logger.warning("Unknown region: '%s'", name)
            return None

        return self._read_single_region(region)

    def read_all(self) -> List[OCRResult]:
        """
        Read all registered regions.

        Returns:
            List of OCRResult for each region.
        """
        if not HAS_TESSERACT:
            logger.error("Tesseract not available.")
            return []

        results = []
        for region in self._regions.values():
            result = self._read_single_region(region)
            if result:
                results.append(result)
        return results

    def read_raw(
        self,
        x: int, y: int,
        width: int, height: int,
        preprocess: str = "default",
    ) -> Optional[str]:
        """
        Read text from an arbitrary screen region (one-shot, no registration).

        Args:
            x, y: Position relative to game window.
            width, height: Region size.
            preprocess: Preprocessing mode.

        Returns:
            Raw OCR text.
        """
        if not HAS_TESSERACT:
            return None

        img = self.screen_cap.capture_region(x, y, width, height)
        if img is None:
            return None

        processed = self._preprocess_image(img, preprocess)
        try:
            text = pytesseract.image_to_string(
                processed, lang=self.lang,
                config=self.TESSERACT_CONFIGS.get("text", "--psm 7"),
            ).strip()
            return text
        except Exception as e:
            logger.error("OCR failed: %s", e)
            return None

    def _read_single_region(self, region: OCRRegion) -> Optional[OCRResult]:
        """Internal: read a single OCR region."""
        # Capture the region
        img = self.screen_cap.capture_region(
            region.x, region.y, region.width, region.height
        )
        if img is None:
            logger.debug("Failed to capture region '%s'", region.name)
            return None

        # Preprocess for better OCR accuracy
        processed = self._preprocess_image(img, region.preprocess)

        # Select Tesseract config based on value type
        if region.value_type in ("int", "number"):
            config = self.TESSERACT_CONFIGS["number"]
        elif region.value_type == "float":
            config = self.TESSERACT_CONFIGS["float"]
        else:
            config = self.TESSERACT_CONFIGS["text"]

        try:
            # Run OCR
            raw_text = pytesseract.image_to_string(
                processed, lang=self.lang, config=config
            ).strip()

            # Get confidence
            try:
                osd = pytesseract.image_to_data(
                    processed, lang=self.lang,
                    config=config, output_type=pytesseract.Output.DICT
                )
                confidences = [
                    int(c) for c in osd.get("conf", [])
                    if str(c).isdigit() and int(c) > 0
                ]
                avg_conf = sum(confidences) / len(confidences) \
                    if confidences else 0.0
            except Exception:
                avg_conf = 0.0

            # Parse value based on type
            parsed = self._parse_value(raw_text, region.value_type)

            # Update region state
            region.last_value = parsed
            region.last_raw = raw_text

            result = OCRResult(
                region_name=region.name,
                raw_text=raw_text,
                parsed_value=parsed,
                confidence=avg_conf,
                timestamp=time.time(),
            )

            logger.debug(
                "OCR '%s': raw='%s', parsed=%s, conf=%.0f%%",
                region.name, raw_text, parsed, avg_conf,
            )
            return result

        except Exception as e:
            logger.error("OCR failed for region '%s': %s", region.name, e)
            return None

    def _preprocess_image(
        self, img: np.ndarray, mode: str = "default"
    ) -> np.ndarray:
        """
        Preprocess image for better OCR accuracy.

        Modes:
            default: Basic cleanup.
            dark: For light text on dark background.
            light: For dark text on light background.
            number: Optimized for digit recognition.
        """
        # Upscale small images for better OCR
        h, w = img.shape[:2]
        if h < 40:
            scale = max(2, 40 // h)
            img = cv2.resize(
                img, (w * scale, h * scale),
                interpolation=cv2.INTER_CUBIC
            )

        # Convert to grayscale
        if len(img.shape) == 3:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        else:
            gray = img.copy()

        if mode == "dark":
            # Light text on dark background: invert
            gray = cv2.bitwise_not(gray)
            # Increase contrast
            gray = cv2.convertScaleAbs(gray, alpha=1.5, beta=20)
            # Threshold
            _, gray = cv2.threshold(
                gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
            )

        elif mode == "light":
            # Dark text on light background
            gray = cv2.convertScaleAbs(gray, alpha=1.3, beta=10)
            _, gray = cv2.threshold(
                gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
            )

        elif mode == "number":
            # Optimized for numbers
            gray = cv2.convertScaleAbs(gray, alpha=2.0, beta=0)
            _, gray = cv2.threshold(gray, 128, 255, cv2.THRESH_BINARY)
            # Remove noise
            kernel = np.ones((2, 2), np.uint8)
            gray = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)

        else:
            # Default: adaptive threshold
            gray = cv2.adaptiveThreshold(
                gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY, 11, 2
            )

        # Add border for better Tesseract recognition
        gray = cv2.copyMakeBorder(
            gray, 10, 10, 10, 10,
            cv2.BORDER_CONSTANT, value=255
        )

        return gray

    @staticmethod
    def _parse_value(text: str, value_type: str) -> Any:
        """Parse OCR text into the expected value type."""
        # Clean common OCR artifacts
        text = text.strip()
        text = text.replace("O", "0").replace("o", "0")
        text = text.replace("l", "1").replace("I", "1")
        text = text.replace(",", "")
        text = text.replace(" ", "")

        if value_type == "int" or value_type == "number":
            # Extract digits only
            digits = re.sub(r"[^\d\-]", "", text)
            try:
                return int(digits) if digits else 0
            except ValueError:
                return 0

        elif value_type == "float":
            # Extract number with decimal
            match = re.search(r"[\d]+\.?[\d]*", text)
            if match:
                try:
                    return float(match.group())
                except ValueError:
                    return 0.0
            return 0.0

        else:
            return text
