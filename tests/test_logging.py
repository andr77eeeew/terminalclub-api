import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import pytest
import structlog
from fastapi.responses import Response, StreamingResponse
from fastapi.testclient import TestClient

from terminalclub_api.core.settings import Settings
from terminalclub_api.main import create_app


def parse_logs(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def test_request_logs_basic_fields(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(Settings(log_format="json", log_level="INFO"))

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"pong": "ok"}

    with TestClient(app) as client:
        response = client.get("/ping")

    logs = parse_logs(capsys.readouterr().out)

    assert response.status_code == 200
    assert len(logs) == 1

    log = logs[0]
    assert log["method"] == "GET"
    assert log["path"] == "/ping"
    assert log["status_code"] == 200
    assert isinstance(log["duration_ms"], (int, float))
    assert log["request_id"] == response.headers["X-Request-ID"]


def test_unique_request_id(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(Settings(log_format="json", log_level="INFO"))

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"pong": "ok"}

    with TestClient(app) as client:
        r1 = client.get("/ping")

        r2 = client.get("/ping", headers={"X-Request-ID": "fake"})

    logs = parse_logs(capsys.readouterr().out)

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.headers["X-Request-ID"] != r2.headers["X-Request-ID"]
    assert len(logs) == 2

    log1 = logs[0]
    assert log1["method"] == "GET"
    assert log1["path"] == "/ping"
    assert log1["status_code"] == 200
    assert isinstance(log1["duration_ms"], (int, float))
    assert log1["request_id"] == r1.headers["X-Request-ID"]

    log2 = logs[1]
    assert log2["method"] == "GET"
    assert log2["path"] == "/ping"
    assert log2["status_code"] == 200
    assert isinstance(log2["duration_ms"], (int, float))
    assert log2["request_id"] != "fake"
    assert log2["request_id"] == r2.headers["X-Request-ID"]


def test_log_inside_endpoint(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(Settings(log_format="json", log_level="INFO"))

    @app.get("/ping")
    def ping() -> dict[str, str]:
        structlog.get_logger().info("inside")
        return {"pong": "ok"}

    with TestClient(app) as client:
        response = client.get("/ping")

    logs = parse_logs(capsys.readouterr().out)

    assert response.status_code == 200
    assert len(logs) == 2

    assert (
        logs[0]["request_id"]
        == logs[1]["request_id"]
        == response.headers["X-Request-ID"]
    )

    assert logs[0]["event"] == "inside"


def test_response_500(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    @app.get(path="/boom")
    def boom() -> None:
        raise RuntimeError("kaboom")

    with TestClient(app) as client:
        response = client.get("/boom")

    logs = parse_logs(capsys.readouterr().out)

    assert response.status_code == 500
    assert len(logs) == 1

    log = logs[0]
    assert log["status_code"] == 500
    assert log["request_id"] == response.headers["X-Request-ID"]
    assert "RuntimeError: kaboom" in log["exception"]
    assert log["level"] == "error"


def test_post_absence_secrets(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    @app.post(path="/test")
    def test() -> dict[str, str]:
        return {"result": "good"}

    with TestClient(app) as client:
        response = client.post(
            "test?secret=q123",
            json={"password": "p456"},
            headers={"Authorization": "Bearer t789"},
        )

    raw = capsys.readouterr().out
    logs = parse_logs(raw)

    assert len(logs) == 1
    assert logs[0]["path"] == "/test"

    assert response.status_code == 200
    assert "q123" not in raw
    assert "p456" not in raw
    assert "t789" not in raw
    assert "Authorization" not in raw


def test_health_logs(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    with TestClient(app) as client:
        response = client.get("/health")

    assert capsys.readouterr().out == ""
    assert "X-Request-ID" in response.headers

    with TestClient(app) as client:
        response2 = client.post("/health")

    logs = parse_logs(capsys.readouterr().out)
    assert len(logs) == 1
    assert logs[0]["level"] == "warning"
    assert response2.status_code == 405


def test_log_level_warning(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="WARNING"))

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"pong": "ok"}

    with TestClient(app) as client:
        response = client.get("/ping")
        raw1 = capsys.readouterr().out

        response2 = client.post("/ping")
        raw2 = capsys.readouterr().out

    assert response.status_code == 200
    assert parse_logs(raw1) == []

    logs2 = parse_logs(raw2)
    assert response2.status_code == 405
    assert len(logs2) == 1
    assert logs2[0]["level"] == "warning"


def test_log_format_console(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="console", log_level="INFO"))

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"pong": "ok"}

    with TestClient(app) as client:
        response = client.get("/ping")

    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]

    assert response.status_code == 200
    assert len(lines) == 1

    line = lines[0]
    with pytest.raises(json.JSONDecodeError):
        json.loads(line)

    assert "request_completed" in line
    assert "/ping" in line
    assert response.headers["X-Request-ID"] in line


def test_response_error_after_stream_started(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    @app.get("/stream-boom")
    async def stream_boom() -> StreamingResponse:
        async def body() -> AsyncIterator[bytes]:
            yield b"part-1"
            raise RuntimeError("stream boom")

        return StreamingResponse(body(), status_code=200)

    with TestClient(app) as client, pytest.raises(RuntimeError, match="stream boom"):
        client.get("/stream-boom")

    logs = parse_logs(capsys.readouterr().out)
    assert len(logs) == 1

    log = logs[0]
    assert log["status_code"] == 200
    assert log["level"] == "error"
    assert log["event"] == "request_failed"
    assert "RuntimeError: stream boom" in log["exception"]


def test_uvicorn_logs_json_and_access_silenced(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create_app(settings=Settings(log_format="json", log_level="INFO"))

    logging.getLogger("uvicorn.error").info("server started")
    logging.getLogger("uvicorn.access").info('127.0.0.1 -"GET /ping HTTP/1.1" 200')

    logs = parse_logs(capsys.readouterr().out)
    assert len(logs) == 1
    assert logs[0]["logger"] == "uvicorn.error"
    assert logs[0]["event"] == "server started"


def test_5xx_response_logged_as_error(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    @app.get("/unavailable")
    def unavailable() -> Response:
        return Response(status_code=503)

    with TestClient(app) as client:
        response = client.get("/unavailable")

    logs = parse_logs(capsys.readouterr().out)
    assert response.status_code == 503
    assert len(logs) == 1
    assert logs[0]["status_code"] == 503
    assert logs[0]["level"] == "error"
