"""Rejects request bodies that are too large, while they arrive.

Without this, FastAPI would save a 50 GB upload to disk before our code could look at its size.
The Content-Length header allows an early refusal, but a client can omit it, so the bytes are
counted as well.
"""

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Multipart uploads contain a little more than the file: boundaries and part headers.
MULTIPART_OVERHEAD = 16 * 1024
MAX_JSON_BYTES = 1024 * 1024
_MESSAGE = "The request is too large."


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_upload_bytes: int) -> None:
        self.app = app
        self.max_multipart_bytes = max_upload_bytes + MULTIPART_OVERHEAD

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        is_upload = headers.get(b"content-type", b"").startswith(b"multipart/form-data")
        limit = self.max_multipart_bytes if is_upload else MAX_JSON_BYTES

        declared = headers.get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            response = JSONResponse(
                {"detail": _MESSAGE, "code": "request_too_large"}, status_code=413
            )
            await response(scope, receive, send)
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
