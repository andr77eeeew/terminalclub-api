import json
from typing import Any, Protocol

from fastapi.testclient import TestClient

from terminalclub_api.core.settings import Settings


class MakeClient(Protocol):
    def __call__(self, settings: Settings | None = None) -> TestClient: ...


def parse_logs(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.strip()]
