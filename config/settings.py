"""
Configuration management for Flash Player Game Assistant.
Reads/writes settings from/to a JSON config file.
"""

import json
import os
from dataclasses import dataclass, field, asdict
from typing import Optional

from utils.logger import get_logger

# Default config file path (same directory as project root)
DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "config.json",
)


@dataclass
class Settings:
    """Application settings with sensible defaults."""

    # Process / Window
    process_name: str = "flash.exe"
    window_title_keyword: str = "Adobe Flash Player"

    # Emergency stop
    emergency_stop_key: str = "F12"

    # Dry-run mode (test without sending real inputs)
    dry_run: bool = False

    # Auto clicker delays (seconds)
    click_delay_min: float = 0.08
    click_delay_max: float = 0.15
    click_button: str = "left"  # left, right, middle

    # Auto key delays (seconds)
    key_delay_min: float = 0.05
    key_delay_max: float = 0.12

    # Screenshot
    screenshot_dir: str = "screenshots"

    # Logging
    log_level: str = "INFO"
    log_dir: str = "logs"

    # Memory reader
    memory_scan_chunk_size: int = 4096  # bytes per read during scan

    # Input simulation
    mouse_move_duration: float = 0.1  # seconds for mouse movement
    random_offset_pixels: int = 3  # random offset range for clicks

    def save(self, path: Optional[str] = None) -> None:
        """Save settings to JSON file."""
        filepath = path or DEFAULT_CONFIG_PATH
        logger = get_logger("Config")
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(asdict(self), f, indent=2, ensure_ascii=False)
            logger.info("Settings saved to %s", filepath)
        except OSError as e:
            logger.error("Failed to save settings: %s", e)

    @classmethod
    def load(cls, path: Optional[str] = None) -> "Settings":
        """
        Load settings from JSON file.
        Returns defaults if file doesn't exist.
        """
        filepath = path or DEFAULT_CONFIG_PATH
        logger = get_logger("Config")

        if not os.path.exists(filepath):
            logger.info("No config file found, using defaults.")
            settings = cls()
            settings.save(filepath)
            return settings

        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            # Only use known fields, ignore unknown ones
            valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
            filtered = {k: v for k, v in data.items() if k in valid_fields}
            settings = cls(**filtered)
            logger.info("Settings loaded from %s", filepath)
            return settings
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("Failed to load config (%s), using defaults.", e)
            return cls()
