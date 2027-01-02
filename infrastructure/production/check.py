#!/usr/bin/env python3
"""Checks the online version from outside, like a visitor. Needs only Python, no packages.

    python3 infrastructure/production/check.py evidoc.example.org
        after every start: changes nothing
    python3 infrastructure/production/check.py evidoc.test --rehearsal
        on this computer, without a real address or certificate. Also creates an account, an
        organization and a document, asks a question, and downloads the document. Only once in
        15 minutes, because it also tries too many wrong passwords.
"""

import argparse
import gzip
import http.client
import json
import re
import secrets
import socket
import ssl
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
failures = 0


def check(ok: object, what: str, details: object = "") -> None:
    global failures
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {what}" + ("" if ok else f"   {str(details)[:300]}"), flush=True)


class Answer:
    def __init__(self, response: http.client.HTTPResponse) -> None:
        self.status = response.status
        self.headers = {name.lower(): value for name, value in response.getheaders()}
        self.body = response.read()

    def json(self) -> dict:
        return json.loads(self.body)


class Site:
    def __init__(self, address: str, rehearsal: bool) -> None:
        self.address = address
        self.connect_to = "127.0.0.1" if rehearsal else address
        self.tls = ssl.create_default_context()
        if rehearsal:  # a certificate of its own, which no computer trusts
            self.tls.check_hostname = False
            self.tls.verify_mode = ssl.CERT_NONE

    def ask(self, method: str, path: str, body: bytes | None = None, *, https: bool = True, **headers: str) -> Answer:
        connection = http.client.HTTPConnection(self.address, 443 if https else 80, timeout=30)
        plain = socket.create_connection((self.connect_to, connection.port), timeout=30)
        connection.sock = self.tls.wrap_socket(plain, server_hostname=self.address) if https else plain
        try:
            # The usual port is not part of the name.
            connection.request(method, path, body, {"Host": self.address} | headers)
            return Answer(connection.getresponse())
        finally:
            connection.close()

    def can_connect(self, port: int) -> bool:
        try:
            socket.create_connection((self.connect_to, port), timeout=2).close()
            return True
        except OSError:
            return False


def content_security_policy() -> str:
    """As in vite.config.ts, which the browser tests use."""
    source = (ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
    block = re.search(r"contentSecurityPolicy = \[(.*?)\]", source, re.S)
    assert block, "vite.config.ts has changed"
    return "; ".join(re.findall(r'"([^"]+)"', block.group(1)))


def check_outside(site: Site, rehearsal: bool) -> None:
    plain = site.ask("GET", "/login", https=False)
    check(
        plain.status in (301, 308) and plain.headers.get("location") == f"https://{site.address}/login",
        "http leads to https",
        (plain.status, plain.headers.get("location")),
    )
    page = site.ask("GET", "/organizations/x/documents")
    check(page.status == 200 and b'<div id="root">' in page.body, "every address shows the website", page.status)
    check(page.headers.get("content-security-policy") == content_security_policy(), "the website allows only its own scripts", page.headers)
    for name, value in {
        "x-frame-options": "DENY",
        "x-content-type-options": "nosniff",
        "referrer-policy": "no-referrer",
        "strict-transport-security": "max-age=31536000",
        "cache-control": "no-cache",
    }.items():
        check(page.headers.get(name) == value, f"the website sends {name}", page.headers.get(name))
    check("server" not in page.headers, "it does not say which program it is", page.headers.get("server"))

    script = re.search(rb'src="(/assets/[^"]+\.js)"', page.body)
    assert script, "no script in the page"
    asset = site.ask("GET", script[1].decode(), **{"Accept-Encoding": "gzip"})
    check(
        asset.status == 200 and "immutable" in asset.headers.get("cache-control", "") and asset.headers.get("content-encoding") == "gzip",
        "scripts are compressed and kept by browsers",
        asset.headers,
    )
    check(site.ask("GET", "/assets/missing.js").status == 404, "a missing script is not answered with a page")

    ready = site.ask("GET", "/ready")
    check(ready.status == 200 and ready.json()["status"] == "ready", "database, Redis and storage work", ready.body)
    check(ready.headers.get("cache-control") == "no-store", "answers of the API are kept nowhere", ready.headers)
    check(ready.headers.get("content-security-policy", "").startswith("default-src 'none'"), "the API sends its own rules", ready.headers)
    check(site.ask("GET", "/api/v1/organizations").status == 401, "without signing in, there is no data")
    for path in ("/openapi.json", "/docs"):
        check(b"openapi" not in site.ask("GET", path).body.lower(), f"{path} is not there")

    signed = "?X-Amz-Signature=x"
    key = f"/files/organizations/{uuid.uuid4()}/documents/{uuid.uuid4()}"
    check(site.ask("GET", key).status == 404, "documents: not without a signature")
    check(site.ask("GET", key + signed).status in (400, 403), "documents: not with an invented signature")
    check(site.ask("PUT", key + signed, b"x").status == 404, "documents: nobody can write")
    for path in ("/files", "/files/", "/files/" + signed, "/files/organizations/../" + signed, "/minio/health/live"):
        answer = site.ask("GET", path)
        check(b"<ListBucket" not in answer.body and b"<Error>" not in answer.body, f"the storage does not answer to {path}", answer.body)

    # On this computer, the development app may use these ports, so there they say nothing.
    if not rehearsal:
        for name, port in {"PostgreSQL": 5432, "Redis": 6379, "MinIO": 9000, "the API": 8000}.items():
            check(not site.can_connect(port), f"{name} cannot be reached from outside")


def check_everything(site: Site) -> None:
    def ask(method: str, path: str, data: object = None, **headers: str) -> Answer:
        body = None if data is None else json.dumps(data).encode()
        return site.ask(method, f"/api/v1{path}", body, **{"Content-Type": "application/json"} | access | headers)

    access: dict[str, str] = {}
    run = secrets.token_hex(4)
    account = {"email": f"rehearsal-{run}@example.com", "password": secrets.token_urlsafe(16)}
    created = ask("POST", "/auth/register", account | {"name": "Rehearsal"})
    check(created.status in (200, 201), "creating an account", created.body)
    signed_in = ask("POST", "/auth/login", account)
    cookie = signed_in.headers.get("set-cookie", "")
    check(all(word in cookie.lower() for word in ("secure", "httponly", "samesite")), "the cookie is only for https", cookie.split(";")[1:])
    secret = ask("POST", "/auth/login", account, **{"Accept-Encoding": "gzip"})
    check(secret.status == 200 and "content-encoding" not in secret.headers, "answers with a secret are not compressed", secret.headers)
    access["Authorization"] = f"Bearer {signed_in.json()['access_token']}"

    organization = ask("POST", "/organizations", {"name": f"Rehearsal {run}"})
    check(organization.status == 201, "creating an organization", organization.body)
    home = f"/organizations/{organization.json()['id']}"

    text = f"Every employee of Rehearsal {run} gets 27 days of paid vacation per year.\n".encode()
    name = "vacation – 休暇.txt"
    form = b"\r\n".join(
        [b"--limit", f'Content-Disposition: form-data; name="file"; filename="{name}"'.encode(), b"Content-Type: text/plain", b"", text, b"--limit--", b""]
    )
    upload = ask("POST", f"{home}/documents")  # without a file
    check(upload.status == 422, "an upload without a file is refused", upload.status)
    upload = site.ask("POST", f"/api/v1{home}/documents", form, **access | {"Content-Type": "multipart/form-data; boundary=limit"})
    check(upload.status in (200, 201, 202), "uploading a document", upload.body)
    document = f"{home}/documents/{upload.json()['id']}"
    status = ""
    for _ in range(60):
        status = ask("GET", document).json()["status"]
        if status in ("ready", "failed"):
            break
        time.sleep(1)
    check(status == "ready", "the worker processes it", status)

    chat = ask("POST", f"{home}/conversations", {"title": "Vacation"})
    answer = ask("POST", f"{home}/conversations/{chat.json()['id']}/messages", {"question": "How many days of paid vacation do employees get?"})
    check(b"27 days" in answer.body and b"citations" in answer.body, "a question is answered from the document", answer.body)
    messages = f"{home}/conversations/{chat.json()['id']}/messages"
    whole = ask("GET", messages)
    small = ask("GET", messages, **{"Accept-Encoding": "gzip"})
    check(gzip.decompress(small.body) == whole.body, "a chat is compressed on its way", small.headers)

    link = ask("POST", f"{document}/download").json()["url"]
    parts = urlsplit(link)
    check(parts.scheme == "https" and parts.netloc == site.address, "the download has the address of the website", parts.netloc)
    file = site.ask("GET", f"{parts.path}?{parts.query}")
    check(file.status == 200 and file.body == text, "the document comes back unchanged", (file.status, file.body))
    check(file.headers.get("content-disposition", "").startswith("attachment"), "browsers save it and do not open it", file.headers)
    check("sandbox" in file.headers.get("content-security-policy", ""), "nothing in it could run", file.headers)
    other = parts.path[:-1] + ("0" if parts.path[-1] != "0" else "1")
    check(site.ask("GET", f"{other}?{parts.query}").status == 403, "the link does not open another document")

    # Visitors must not be able to choose their own address, or they would escape the limits.
    codes = []
    for number in range(35):
        wrong = {"email": f"nobody-{run}-{number}@example.com", "password": "wrong password"}
        codes.append(ask("POST", "/auth/login", wrong, **{"X-Forwarded-For": f"203.0.113.{number}"}).status)
    check(codes[0] == 401 and codes[-1] == 429, "an invented address does not escape the limits", codes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("address", help="the address of the website, without https://")
    parser.add_argument("--rehearsal", action="store_true", help="on this computer; creates test data")
    options = parser.parse_args()
    its_site = Site(options.address, options.rehearsal)
    try:
        check_outside(its_site, options.rehearsal)
        if options.rehearsal:
            check_everything(its_site)
    except (OSError, ssl.SSLError) as error:
        check(False, "the website can be reached", repr(error))
    print(f"\n{failures} problems" if failures else "\nEverything works.")
    sys.exit(bool(failures))
