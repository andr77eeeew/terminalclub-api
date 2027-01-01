import json
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from terminalclub_api.core.settings import Settings
from terminalclub_api.main import create_app


def parse_logs(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def test_404_response_error(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    with TestClient(app) as client:
        response = client.get("/does-not-exist")

    logs = parse_logs(capsys.readouterr().out)
    body = response.json()

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert body["type"] == "about:blank"
    assert body["title"] == "Not Found"
    assert body["status"] == 404
    assert body["detail"]
    print("Detail", body["detail"])
    assert body["request_id"] == response.headers["X-Request-ID"]

    assert len(logs) == 1
    assert logs[0]["request_id"] == body["request_id"]


def test_405_response_error(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    with TestClient(app) as client:
        response = client.post("/health")

    logs = parse_logs(capsys.readouterr().out)
    body = response.json()

    assert response.status_code == 405
    assert response.headers["content-type"] == "application/problem+json"
    assert body["type"] == "about:blank"
    assert body["title"] == "Method Not Allowed"
    assert body["status"] == 405
    assert body["detail"]
    assert body["request_id"] == response.headers["X-Request-ID"]

    assert len(logs) == 1
    assert logs[0]["request_id"] == body["request_id"]
    assert "allow" in response.headers
    assert "GET" in response.headers["allow"]


def test_401_response_error(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    @app.get("/unauthorized")
    def unauthorized() -> None:
        raise HTTPException(
            status_code=401,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    with TestClient(app) as client:
        response = client.get("/unauthorized")

    logs = parse_logs(capsys.readouterr().out)
    body = response.json()

    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert body["type"] == "about:blank"
    assert body["title"] == "Unauthorized"
    assert body["status"] == 401
    assert body["detail"] == "Invalid token"
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert response.headers["www-authenticate"] == "Bearer"

    assert len(logs) == 1
    assert logs[0]["request_id"] == body["request_id"]


def test_422_response_error(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    class Item(BaseModel):
        age: int

    class ItemResponse(Item):
        id: int

    @app.post("/items", response_model=ItemResponse)
    def items(age: Item) -> ItemResponse:
        return ItemResponse(id=1, **age.model_dump())

    with TestClient(app) as client:
        response = client.post("/items", json={"age": "secret-bad-value"})

    logs = parse_logs(capsys.readouterr().out)
    body = response.json()

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert body["type"] == "about:blank"
    assert body["title"] == "Unprocessable Content"
    assert body["status"] == 422
    assert body["detail"]
    assert len(body["errors"]) == 1
    assert body["errors"][0]["field"] == "body.age"
    assert body["errors"][0]["message"]
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert "secret-bad-value" not in response.text

    assert len(logs) == 1
    assert logs[0]["request_id"] == body["request_id"]


def test_422_broken_json(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    class Item(BaseModel):
        age: int

    class ItemResponse(Item):
        id: int

    @app.post("/items", response_model=ItemResponse)
    def items(age: Item) -> ItemResponse:
        return ItemResponse(id=1, **age.model_dump())

    with TestClient(app) as client:
        response = client.post(
            "/items",
            content=b'{"age": "super-secret-broken',
            headers={"Content-Type": "application/json"},
        )

    logs = parse_logs(capsys.readouterr().out)
    body = response.json()

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert body["type"] == "about:blank"
    assert body["title"] == "Unprocessable Content"
    assert body["status"] == 422
    assert body["detail"]
    assert len(body["errors"]) == 1
    assert body["errors"][0]["field"]
    assert body["errors"][0]["message"]
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert "super-secret-broken" not in response.text

    assert len(logs) == 1
    assert logs[0]["request_id"] == body["request_id"]


def test_500_response_error(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("db_password=topsecret123")

    with TestClient(app) as client:
        response = client.get("/boom")

    logs = parse_logs(capsys.readouterr().out)
    body = response.json()

    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    assert body["type"] == "about:blank"
    assert body["title"] == "Internal Server Error"
    assert body["detail"] == "Internal Server Error"
    assert body["status"] == 500
    assert body["request_id"] == response.headers["X-Request-ID"]

    assert "RuntimeError" not in response.text
    assert "topsecret123" not in response.text
    assert "Traceback" not in response.text

    assert len(logs) == 1
    assert logs[0]["request_id"] == body["request_id"]
    assert "RuntimeError: db_password=topsecret123" in logs[0]["exception"]


def test_openapi_422_uses_problem_details() -> None:
    app = create_app(
        settings=Settings(docs_enabled=True, log_format="json", log_level="INFO")
    )

    class Item(BaseModel):
        age: int

    @app.post("/items")
    def create_item(item: Item) -> dict[str, int]:
        return {"age": item.age}

    with TestClient(app) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
    schema = response.json()

    resp_422 = schema["paths"]["/items"]["post"]["responses"]["422"]
    assert "application/problem+json" in resp_422["content"]
    assert "application/json" not in resp_422["content"]
    assert (
        resp_422["content"]["application/problem+json"]["schema"]["$ref"]
        == "#/components/schemas/ValidationProblemDetails"
    )

    components = schema["components"]["schemas"]
    assert "ValidationProblemDetails" in components
    assert "ValidationErrorItem" in components
    assert "HTTPValidationError" not in components
    assert "validationError" not in components
