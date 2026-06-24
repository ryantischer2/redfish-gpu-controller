import asyncio
import json
import uuid

from app.models import AuditLog
from app.services.audit import record_audit


class FakeAuditSession:
    def __init__(self) -> None:
        self.added: list[object] = []

    def add(self, value: object) -> None:
        self.added.append(value)


def test_record_audit_redacts_sensitive_payloads_before_persisting() -> None:
    tenant_id = uuid.uuid4()
    raw_image_url = "https://redfish:image-pass@images.example.test/boot.iso?token=raw-token"
    raw_pem = "-----BEGIN CERTIFICATE-----\nraw-certificate\n-----END CERTIFICATE-----"
    session = FakeAuditSession()

    entry = asyncio.run(
        record_audit(
            session,  # type: ignore[arg-type]
            tenant_id=tenant_id,
            actor_user_id=None,
            action="endpoint.update",
            resource_type="endpoint",
            resource_id=str(uuid.uuid4()),
            before={"labels": {"password": "old-password"}},
            after={
                "endpoint_ids": [str(uuid.uuid4())],
                "image": raw_image_url,
                "confirmation_token": "approve-operation",
                "labels": {
                    "pem_bundle": raw_pem,
                    "execution_parameters_encrypted": "ciphertext",
                },
            },
        )
    )

    assert session.added == [entry]
    assert isinstance(entry, AuditLog)
    rendered = json.dumps({"before": entry.before, "after": entry.after})
    assert str(tenant_id) not in rendered
    assert "redfish:image-pass" not in rendered
    assert "raw-token" not in rendered
    assert "approve-operation" not in rendered
    assert "old-password" not in rendered
    assert "raw-certificate" not in rendered
    assert "ciphertext" not in rendered
    assert entry.after is not None
    assert entry.after["image"]["redacted"] is True
    assert entry.after["image"]["hostname"] == "images.example.test"
