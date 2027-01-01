import json
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.utils import is_body_allowed_for_status_code
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

PROBLEM_JSON_MEDIA_TYPE = "application/problem+json"


def _get_request_id() -> str | None:
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    return request_id if isinstance(request_id, str) else None


def problem_response(
    status_code: int,
    detail: str,
    headers: Mapping[str, str] | None = None,
    extra: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> JSONResponse:
    try:
        title = HTTPStatus(status_code).phrase
    except ValueError:
        title = "Error"

    content: dict[str, Any] = {
        "type": "about:blank",
        "title": title,
        "status": status_code,
        "detail": detail,
        "request_id": request_id if request_id is not None else _get_request_id(),
    }
    if extra:
        content.update(extra)
    return JSONResponse(
        status_code=status_code,
        content=content,
        headers=headers,
        media_type=PROBLEM_JSON_MEDIA_TYPE,
    )


async def http_exception_handler(_request: Request, exc: Exception) -> Response:
    if not isinstance(exc, StarletteHTTPException):
        raise exc
    if not is_body_allowed_for_status_code(exc.status_code):
        return Response(status_code=exc.status_code, headers=exc.headers)
    detail = (
        exc.detail
        if isinstance(exc.detail, str)
        else json.dumps(exc.detail, ensure_ascii=False, default=str)
    )
    return problem_response(
        status_code=exc.status_code,
        detail=detail,
        headers=exc.headers,
    )


async def validation_exception_handler(
    _request: Request,
    exc: Exception,
) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc

    raw_errors = exc.errors()
    if _is_malformed_json_body(exc, raw_errors):
        return problem_response(
            status_code=400, detail="Malformed JSON in request body"
        )
    payload = ValidationProblemDetails(
        title=HTTPStatus(422).phrase,
        request_id=_get_request_id(),
        errors=[
            ValidationErrorItem(
                field=".".join(str(part) for part in err.get("loc", ())),
                message=str(err.get("msg", "")),
            )
            for err in raw_errors
        ],
    )
    return JSONResponse(
        status_code=payload.status,
        content=payload.model_dump(),
        media_type=PROBLEM_JSON_MEDIA_TYPE,
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    _customize_openapi(app)


class ValidationErrorItem(BaseModel):
    field: str
    message: str


class ValidationProblemDetails(BaseModel):
    type: str = "about:blank"
    title: str = "Unprocessable Content"
    status: int = 422
    detail: str = "Request validation failed"
    request_id: str | None = None
    errors: list[ValidationErrorItem]


def _customize_openapi(app: FastAPI) -> None:
    default_openapi = app.openapi

    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema

        schema = default_openapi()
        schemas = schema.setdefault("components", {}).setdefault("schemas", {})

        replaced = False
        for path_item in schema.get("paths", {}).values():
            if not isinstance(path_item, dict):
                continue
            for operation in path_item.values():
                if not isinstance(operation, dict):
                    continue
                responses = operation.get("responses")
                if not isinstance(responses, dict) or "422" not in responses:
                    continue
                content = responses["422"].get("content")
                if isinstance(content, dict) and "application/json" in content:
                    content.pop("application/json")
                    content[PROBLEM_JSON_MEDIA_TYPE] = {
                        "schema": {
                            "$ref": "#/components/schemas/ValidationProblemDetails"
                        }
                    }
                    replaced = True
        if replaced:
            validation_schema = ValidationProblemDetails.model_json_schema(
                ref_template="#/components/schemas/{model}"
            )
            defs = validation_schema.pop("$defs", {})
            schemas.update(defs)
            schemas["ValidationProblemDetails"] = validation_schema
            for unused in ("HTTPValidationError", "ValidationError"):
                if not _is_schema_referenced(schema, unused):
                    schemas.pop(unused, None)

        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]


def _is_schema_referenced(schema: dict[str, Any], name: str) -> bool:
    target = f"#/components/schemas/{name}"

    def _walk(node: Any) -> bool:
        if isinstance(node, dict):
            if node.get("$ref") == target:
                return True
            return any(_walk(v) for v in node.values())
        if isinstance(node, list):
            return any(_walk(item) for item in node)
        return False

    for key, value in schema.items():
        if key == "components" and isinstance(value, dict):
            schemas = value.get("schemas", {})
            if isinstance(schemas, dict):
                other_schemas = {k: v for k, v in schemas.items() if k != name}
                if _walk(other_schemas):
                    return True
            other_components = {k: v for k, v in value.items() if k != "schemas"}
            if _walk(other_components):
                return True
        elif _walk(value):
            return True
    return False


def _is_malformed_json_body(
    exc: RequestValidationError,
    raw_errors: Sequence[Any],
) -> bool:
    if len(raw_errors) != 1:
        return False
    err = raw_errors[0]
    if not isinstance(err, Mapping):
        return False
    loc = err.get("loc")
    return (
        err.get("type") == "json_invalid"
        and err.get("msg") == "JSON decode error"
        and err.get("input") == {}
        and "url" not in err
        and isinstance(loc, tuple)
        and len(loc) == 2
        and loc[0] == "body"
        and isinstance(loc[1], int)
        and isinstance(exc.body, str)
    )
