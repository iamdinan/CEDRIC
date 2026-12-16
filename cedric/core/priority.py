"""Process priority management."""

import logging
from contextlib import contextmanager
from typing import Iterator

import psutil

logger = logging.getLogger("cedric.priority")


def set_below_normal_priority() -> None:
    """Lowers Cedric's priority so it does not disturb foreground work."""
    try:
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        logger.info("Process priority set to BELOW_NORMAL_PRIORITY_CLASS.")
    except Exception as e:
        logger.error(f"Failed to set process priority: {e}", exc_info=True)


@contextmanager
def normal_priority() -> Iterator[None]:
    """Launch programs inside this: they would otherwise inherit Cedric's lower priority."""
    process = psutil.Process()
    previous = None
    try:
        previous = process.nice()
        process.nice(psutil.NORMAL_PRIORITY_CLASS)
    except Exception as e:
        logger.debug(f"Could not raise the priority: {e}")
    try:
        yield
    finally:
        if previous is not None:
            try:
                process.nice(previous)
            except Exception as e:
                logger.debug(f"Could not restore the priority: {e}")
