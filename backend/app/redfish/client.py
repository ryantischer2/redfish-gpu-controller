import time
import ssl
from typing import Any, Literal

import httpx
from pydantic import BaseModel


RedfishMethod = Literal["GET", "HEAD", "POST", "PATCH", "PUT", "DELETE"]
HttpxVerify = bool | ssl.SSLContext
READ_ONLY_METHODS = {"GET", "HEAD"}
WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}


class RedfishResponse(BaseModel):
    method: str
    uri: str
    status_code: int
    headers: dict[str, str]
    json_body: dict | list | None
    text_body: str | None
    elapsed_ms: int
    etag: str | None = None


class RedfishClientError(RuntimeError):
    pass


class DeterministicRedfishClient:
    def __init__(
        self,
        base_url: str,
        *,
        verify_tls: HttpxVerify = True,
        timeout_seconds: float = 10.0,
        auth: tuple[str, str] | None = None,
        allow_writes: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.verify_tls = verify_tls
        self.timeout_seconds = timeout_seconds
        self.auth = auth
        self.allow_writes = allow_writes

    async def request(
        self,
        method: RedfishMethod,
        uri: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> RedfishResponse:
        method = method.upper()  # type: ignore[assignment]
        self._validate_request(method, uri)
        started = time.perf_counter()
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            verify=self.verify_tls,
            follow_redirects=method in READ_ONLY_METHODS,
            auth=self.auth,
        ) as client:
            response = await client.request(method, f"{self.base_url}{uri}", json=json_body, headers=headers)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        body: dict | list | None = None
        text_body: str | None = None
        if response.content:
            content_type = response.headers.get("content-type", "")
            if "json" in content_type:
                body = response.json()
            else:
                text_body = response.text[:4096]
        return RedfishResponse(
            method=method,
            uri=uri,
            status_code=response.status_code,
            headers=dict(response.headers),
            json_body=body,
            text_body=text_body,
            elapsed_ms=elapsed_ms,
            etag=response.headers.get("etag"),
        )

    async def get(self, uri: str) -> RedfishResponse:
        return await self.request("GET", uri)

    async def head(self, uri: str) -> RedfishResponse:
        return await self.request("HEAD", uri)

    def _validate_request(self, method: str, uri: str) -> None:
        if method not in READ_ONLY_METHODS | WRITE_METHODS:
            raise RedfishClientError(f"unsupported Redfish method: {method}")
        if not uri.startswith("/redfish/v1/") and uri != "/redfish/v1":
            raise RedfishClientError("Redfish URI must stay under /redfish/v1")
        if method in WRITE_METHODS and not self.allow_writes:
            raise RedfishClientError("write method requested while writes are disabled")
        if "/Actions/" in uri and method in READ_ONLY_METHODS:
            raise RedfishClientError("actions are discovered from payloads, not invoked during reads")
