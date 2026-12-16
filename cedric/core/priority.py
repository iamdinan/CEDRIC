"""Process priority management."""

import logging

import psutil

logger = logging.getLogger("cedric.priority")


def set_below_normal_priority() -> None:
    """Lowers Cedric's priority so it does not disturb foreground work."""
    try:
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        logger.info("Process priority set to BELOW_NORMAL_PRIORITY_CLASS.")
    except Exception as e:
        logger.error(f"Failed to set process priority: {e}", exc_info=True)
