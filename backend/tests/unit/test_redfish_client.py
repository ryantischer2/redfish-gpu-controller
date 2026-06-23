import asyncio

import pytest

from app.redfish.client import DeterministicRedfishClient, RedfishClientError, validate_redfish_uri


class FakeResponse:
    content = b""
    headers = {}
    status_code = 307


class CapturingAsyncClient:
    calls: list[dict] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    async def request(self, method, url, **kwargs):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "client_kwargs": self.kwargs,
                "request_kwargs": kwargs,
            }
        )
        return FakeResponse()


def test_redfish_write_requests_do_not_follow_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    CapturingAsyncClient.calls = []
    monkeypatch.setattr("app.redfish.client.httpx.AsyncClient", CapturingAsyncClient)
    client = DeterministicRedfishClient("https://bmc.example.test", allow_writes=True)

    asyncio.run(client.request("POST", "/redfish/v1/Systems/1/Actions/ComputerSystem.Reset", json_body={}))

    assert CapturingAsyncClient.calls[0]["client_kwargs"]["follow_redirects"] is False


def test_redfish_read_requests_follow_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    CapturingAsyncClient.calls = []
    monkeypatch.setattr("app.redfish.client.httpx.AsyncClient", CapturingAsyncClient)
    client = DeterministicRedfishClient("https://bmc.example.test")

    asyncio.run(client.get("/redfish/v1/"))

    assert CapturingAsyncClient.calls[0]["client_kwargs"]["follow_redirects"] is True


def test_redfish_write_requests_still_require_explicit_write_mode() -> None:
    client = DeterministicRedfishClient("https://bmc.example.test")

    with pytest.raises(RedfishClientError, match="writes are disabled"):
        asyncio.run(client.request("POST", "/redfish/v1/Systems/1/Actions/ComputerSystem.Reset"))


@pytest.mark.parametrize(
    "uri",
    [
        "/redfish/v1/../../admin",
        "/redfish/v1/%2e%2e/admin",
        "/redfish/v1/Systems%2f..%2fadmin",
        "/redfish/v1\\Systems\\1",
        "https://evil.example.test/redfish/v1/",
    ],
)
def test_redfish_uri_validation_rejects_path_escape(uri: str) -> None:
    with pytest.raises(RedfishClientError):
        validate_redfish_uri(uri)


def test_redfish_uri_validation_allows_redfish_relative_paths() -> None:
    assert validate_redfish_uri("/redfish/v1/Systems/1") == "/redfish/v1/Systems/1"
