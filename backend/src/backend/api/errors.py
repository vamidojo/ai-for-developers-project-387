from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler as default_http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        field_errors: list[dict[str, str]] | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.field_errors = field_errors


def _validation_field_code(error: Mapping[str, Any]) -> str:
    error_type = error.get("type")
    if error_type == "missing":
        return "REQUIRED"
    if error_type in {
        "greater_than_equal",
        "less_than_equal",
        "string_too_long",
        "string_too_short",
    }:
        return "OUT_OF_RANGE"
    return "INVALID_FORMAT"


async def api_error_handler(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, ApiError)
    content: dict[str, Any] = {"code": error.code}
    if error.field_errors is not None:
        content["fieldErrors"] = error.field_errors
    return JSONResponse(status_code=error.status_code, content=content)


async def request_validation_error_handler(
    request: Request,
    error: Exception,
) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    errors = error.errors()
    if any(item.get("type") == "json_invalid" for item in errors):
        return JSONResponse(status_code=400, content={"code": "MALFORMED_JSON"})

    field_errors = [
        {
            "field": str(item.get("loc", ["body"])[-1]),
            "code": _validation_field_code(item),
        }
        for item in errors
    ]
    return JSONResponse(
        status_code=422,
        content={"code": "VALIDATION_FAILED", "fieldErrors": field_errors},
    )


async def http_exception_handler(
    request: Request,
    error: Exception,
) -> Response:
    assert isinstance(error, StarletteHTTPException)
    if error.status_code == 400:
        return JSONResponse(status_code=400, content={"code": "MALFORMED_JSON"})
    return await default_http_exception_handler(request, error)


async def unexpected_error_handler(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"code": "INTERNAL_ERROR"},
        headers={"Cache-Control": "no-store"},
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, request_validation_error_handler)
    app.add_exception_handler(Exception, unexpected_error_handler)
