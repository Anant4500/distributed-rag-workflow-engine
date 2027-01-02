"""Application errors that map to a clean JSON response: {"detail": ..., "code": ...}.

Services raise these instead of FastAPI's HTTPException, so the same service code can be used by
the worker, which has no HTTP. `code` is stable and machine-readable; `detail` is for people.
"""

import json

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response


class AppError(Exception):
    status_code = 400

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


class UnauthorizedError(AppError):
    """Not signed in, or the credentials are invalid."""

    status_code = 401


class ForbiddenError(AppError):
    """Signed in and a member, but the role does not allow this action."""

    status_code = 403


class NotFoundError(AppError):
    """Missing, or not visible to this user. Deliberately the same answer for both."""

    status_code = 404


class ConflictError(AppError):
    status_code = 409


class PayloadTooLargeError(AppError):
    status_code = 413


class UnprocessableError(AppError):
    """The request is well-formed, but its content is not acceptable."""

    status_code = 422


class TooManyRequestsError(AppError):
    """A limit is reached. `retry_after` says in how many seconds it is worth trying again."""

    status_code = 429

    def __init__(self, code: str, detail: str, retry_after: int) -> None:
        super().__init__(code, detail)
        self.retry_after = retry_after


class ServiceUnavailableError(AppError):
    """A dependency failed. Trying again later may work."""

    status_code = 503


def error_response(exc: AppError) -> JSONResponse:
    headers = {}
    if exc.status_code == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if isinstance(exc, TooManyRequestsError):
        headers["Retry-After"] = str(exc.retry_after)
    return JSONResponse(
        {"detail": exc.detail, "code": exc.code}, status_code=exc.status_code, headers=headers
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return error_response(exc)

    @app.exception_handler(RequestValidationError)
    def handle_invalid_request(_request: Request, exc: RequestValidationError) -> Response:
        """As FastAPI does it, but also for input that is no valid text. It is repeated in the
        answer, which would fail, and so end as an error of the server."""
        problems = jsonable_encoder(
            exc.errors(), custom_encoder={bytes: lambda value: value.decode("utf-8", "replace")}
        )
        body = json.dumps({"detail": problems})  # only ASCII: everything else is escaped
        return Response(body, status_code=422, media_type="application/json")
