"""Rejects request bodies that are too large, or from strangers, while they arrive.

Without this, FastAPI would save a 50 GB upload to disk before our code could look at its size.
The Content-Length header allows an early refusal, but a client can omit it, so the bytes are
counted as well.

FastAPI also saves an upload before it looks at who sends it. So that strangers cannot fill the
disk, an upload without a valid access token is not saved. It is still read to its end: many
browsers show only "connection lost" if the answer comes before that, and then the website could not
renew a session that has expired.
"""

from collections.abc import Callable

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import AppError, error_response

# Multipart uploads contain a little more than the file: boundaries and part headers.
MULTIPART_OVERHEAD = 16 * 1024
MAX_JSON_BYTES = 1024 * 1024
_MESSAGE = "The request is too large."


class BodyLimitMiddleware:
    """`check_sign_in` gets the Authorization header of an upload. It raises `AppError` if that is
    not enough."""

    def __init__(
        self, app: ASGIApp, max_upload_bytes: int, check_sign_in: Callable[[str | None], None]
    ) -> None:
        self.app = app
        self.check_sign_in = check_sign_in
        self.max_multipart_bytes = max_upload_bytes + MULTIPART_OVERHEAD

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)  # reads a header that is sent twice like FastAPI does
        is_upload = headers.get("content-type", "").lower().startswith("multipart/form-data")
        limit = self.max_multipart_bytes if is_upload else MAX_JSON_BYTES

        declared = headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            await _too_large()(scope, receive, send)
            return
        if is_upload:
            try:
                self.check_sign_in(headers.get("authorization"))
            except AppError as exc:
                is_small = await _forget_body(receive, limit)
                await (error_response(exc) if is_small else _too_large())(scope, receive, send)
                return

        received = 0

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(status_code=413, detail=_MESSAGE)
            return message

        await self.app(scope, counting_receive, send)


def _too_large() -> JSONResponse:
    return JSONResponse({"detail": _MESSAGE, "code": "request_too_large"}, status_code=413)


async def _forget_body(receive: Receive, limit: int) -> bool:
    """Read a body to its end and keep nothing. False if it is larger than `limit`."""
    received = 0
    while received <= limit:
        message = await receive()
        received += len(message.get("body", b""))
        if not message.get("more_body"):  # also if the client has gone away
            break
    return received <= limit
