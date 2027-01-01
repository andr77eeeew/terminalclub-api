from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from helpers import parse_logs
from pydantic import BaseModel, Json

from terminalclub_api.core.settings import Settings
from terminalclub_api.main import create_app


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


def test_400_broken_json(capsys: pytest.CaptureFixture[str]) -> None:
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

    assert response.status_code == 400
    assert response.headers["content-type"] == "application/problem+json"
    assert body["type"] == "about:blank"
    assert body["title"] == "Bad Request"
    assert body["status"] == 400
    assert body["detail"] == "Malformed JSON in request body"
    assert "errors" not in body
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
    assert "ValidationError" not in components


@pytest.mark.parametrize("status_code", [204, 304])
def test_bodyless_http_exception(
    capsys: pytest.CaptureFixture[str],
    status_code: int,
) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    @app.get("/no-body")
    def no_body() -> None:
        raise HTTPException(status_code=status_code)

    with TestClient(app) as client:
        response = client.get("/no-body")

    logs = parse_logs(capsys.readouterr().out)

    assert response.status_code == status_code
    assert response.content == b""
    assert "X-Request-ID" in response.headers
    assert len(logs) == 1
    assert logs[0]["status_code"] == status_code
    assert logs[0]["request_id"] == response.headers["X-Request-ID"]


def test_openapi_preserves_custom_validation_error_schema() -> None:
    app = create_app(
        settings=Settings(docs_enabled=True, log_format="json", log_level="INFO")
    )

    class ValidationError(BaseModel):
        code: str

    class Item(BaseModel):
        age: int

    @app.get("/custom-error", response_model=ValidationError)
    def custom_error() -> ValidationError:
        return ValidationError(code="bad")

    @app.post("/items")
    def create_item(item: Item) -> dict[str, int]:
        return {"age": item.age}

    with TestClient(app) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    components = schema["components"]["schemas"]

    assert "ValidationError" in components
    assert "HTTPValidationError" not in components
    assert (
        schema["paths"]["/custom-error"]["get"]["responses"]["200"]["content"][
            "application/json"
        ]["schema"]["$ref"]
        == "#/components/schemas/ValidationError"
    )


def test_422_multiple_validation_errors(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    class Item(BaseModel):
        age: int
        count: int

    @app.post("/items")
    def create_item(item: Item) -> dict[str, int]:
        return {"age": item.age, "count": item.count}

    with TestClient(app) as client:
        response = client.post(
            "/items", json={"age": "not-in-int", "count": "also-bad"}
        )

    body = response.json()
    assert response.status_code == 422
    assert len(body["errors"]) == 2
    assert {err["field"] for err in body["errors"]} == {"body.age", "body.count"}
    assert all(err["message"] for err in body["errors"])


def test_422_invalid_json_query_param(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    @app.get("/search")
    def search(f: Json[Any]) -> dict[str, Any]:
        return {"f": f}

    with TestClient(app) as client:
        response = client.get("/search?f={bad")

    logs = parse_logs(capsys.readouterr().out)
    body = response.json()

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert body["status"] == 422
    assert len(body["errors"]) == 1
    assert body["errors"][0]["field"] == "query.f"
    assert body["errors"][0]["message"]
    assert "{bad" not in response.text
    assert len(logs) == 1
    assert logs[0]["request_id"] == body["request_id"]


def test_422_invalid_json_body_field_with_other_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    class Payload(BaseModel):
        settings: Json[Any]
        age: int

    @app.post("/settings")
    def update_settings(payload: Payload) -> dict[str, Any]:
        return {"age": payload.age}

    with TestClient(app) as client:
        response = client.post("/settings", json={"settings": "{bad", "age": "x"})

    body = response.json()

    assert response.status_code == 422
    assert len(body["errors"]) == 2
    assert {err["field"] for err in body["errors"]} == {
        "body.settings",
        "body.age",
    }
    assert "{bad" not in response.text


def test_422_invalid_json_in_list_body(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(settings=Settings(log_format="json", log_level="INFO"))

    @app.post("/batch")
    def batch(items: list[Json[Any]]) -> dict[str, int]:
        return {"count": len(items)}

    with TestClient(app) as client:
        response = client.post("/batch", json=["{bad"])

    body = response.json()

    assert response.status_code == 422
    assert len(body["errors"]) == 1
    assert body["errors"][0]["field"] == "body.0"
    assert "{bad" not in response.text
