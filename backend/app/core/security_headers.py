"""Headers that tell browsers what they must not do with our answers. See docs/security.md.

The API sends data, not pages, so almost everything can be forbidden. The website has its own list
in frontend/vite.config.ts.
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# The interactive documentation is a page that loads its scripts from elsewhere. It exists only in
# development (see app/main.py).
DOCS_PATHS = ("/docs", "/redoc")

_ALWAYS = {
    # Do not guess that a text could be a script.
    "X-Content-Type-Options": "nosniff",
    # Never inside a page of somebody else, who could put invisible buttons over it.
    "X-Frame-Options": "DENY",
    # The address of a page contains IDs. Other websites do not need to know them.
    "Referrer-Policy": "no-referrer",
}
# If a browser ever shows an answer as a page, nothing in it may run or load anything.
_NOTHING_ALLOWED = "default-src 'none'; frame-ancestors 'none'"
_ONE_YEAR = 365 * 24 * 3600


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, https_only: bool) -> None:
        self.app = app
        self.https_only = https_only

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(_ALWAYS)
                if not scope["path"].startswith(DOCS_PATHS):
                    headers["Content-Security-Policy"] = _NOTHING_ALLOWED
                # Answers contain private data. No browser or proxy may keep a copy.
                headers.setdefault("Cache-Control", "no-store")
                if self.https_only:
                    # The browser never tries plain HTTP again, where others could listen.
                    headers["Strict-Transport-Security"] = f"max-age={_ONE_YEAR}"
            await send(message)

        await self.app(scope, receive, send_with_headers)
