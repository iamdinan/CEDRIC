"""Shared fixtures."""

import pytest
from cedric.core.stt import VoskSTT


@pytest.fixture(scope="session")
def stt():
    """The speech model takes a while to load, so all tests share one."""
    return VoskSTT()
