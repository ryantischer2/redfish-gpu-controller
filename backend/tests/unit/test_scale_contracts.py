import uuid

from app.api.routes.endpoints import _decode_endpoint_cursor, _encode_endpoint_cursor
from app.models import Endpoint


def test_endpoint_cursor_contract_handles_thousands_of_mock_endpoints() -> None:
    endpoints = [
        Endpoint(id=uuid.uuid4(), hostname=f"bmc-{index:05d}", address=f"10.0.{index // 255}.{index % 255}")
        for index in range(3000)
    ]

    checkpoints = [_decode_endpoint_cursor(_encode_endpoint_cursor(endpoint)) for endpoint in endpoints[::250]]

    assert len(checkpoints) == 12
    assert checkpoints[0][0] == "bmc-00000"
    assert checkpoints[-1][0] == "bmc-02750"
