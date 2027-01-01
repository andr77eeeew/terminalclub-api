import logging
from collections.abc import Iterator
from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient
from helpers import MakeClient

from terminalclub_api.core.settings import Settings
from terminalclub_api.main import create_app


@pytest.fixture
def make_client() -> Iterator[MakeClient]:
    with ExitStack() as stack:

        def _make_client(settings: Settings | None = None) -> TestClient:
            return stack.enter_context(TestClient(create_app(settings)))

        yield _make_client


@pytest.fixture(autouse=True)
def silence_test_client_logs() -> Iterator[None]:
    loggers = [logging.getLogger(name) for name in ("httpx2", "httpcore")]
    previous_levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.setLevel(logging.WARNING)
    try:
        yield
    finally:
        for logger, level in zip(loggers, previous_levels, strict=True):
            logger.setLevel(level)
