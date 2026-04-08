"""
Flash Player Game Assistant - Main Entry Point.

A support tool for single-player Flash games running on Adobe Flash Player.
Features: window detection, screen capture, input simulation,
auto clicker/key, memory scanner.

Usage:
    python main.py                  # Normal mode
    python main.py --dry-run        # Test mode (no real input sent)
    python main.py --debug          # Verbose logging

Press F12 at any time for emergency stop.
"""

import argparse
import sys
import os

# Ensure project root is on the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils.logger import setup_logger
from config.settings import Settings
from gui.app import FlashAssistantApp


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Flash Player Game Assistant - Support tool for Flash games",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python main.py                  # Normal mode\n"
            "  python main.py --dry-run        # Test mode\n"
            "  python main.py --debug          # Verbose logging\n"
            "\nPress F12 at any time for emergency stop."
        ),
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Test mode: log all actions but don't send real input.",
    )
    parser.add_argument(
        "--debug", action="store_true",
        help="Enable debug-level logging.",
    )
    parser.add_argument(
        "--config", type=str, default=None,
        help="Path to config.json file.",
    )
    return parser.parse_args()


def main() -> None:
    """Application entry point."""
    args = parse_args()

    # Load settings
    settings = Settings.load(args.config)

    # Override settings with CLI args
    if args.dry_run:
        settings.dry_run = True
    if args.debug:
        settings.log_level = "DEBUG"

    # Setup logging
    log_dir = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        settings.log_dir,
    )
    logger = setup_logger(
        name="FlashAssistant",
        log_dir=log_dir,
        log_level=settings.log_level,
    )

    logger.info("=" * 50)
    logger.info("Flash Player Game Assistant v1.0")
    logger.info("=" * 50)
    logger.info("Mode: %s", "DRY-RUN" if settings.dry_run else "LIVE")
    logger.info("Process: %s", settings.process_name)
    logger.info("Emergency stop: %s", settings.emergency_stop_key)

    # Launch GUI
    try:
        app = FlashAssistantApp(settings)
        app.run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
    except Exception as e:
        logger.critical("Unhandled error: %s", e, exc_info=True)
        sys.exit(1)

    logger.info("Application exited.")


if __name__ == "__main__":
    main()
