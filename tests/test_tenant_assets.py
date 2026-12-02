from typing import Any

import pytest

from src.tenant_assets import (
    AccountState,
    AssetPipeline,
    AssetReady,
    TenantOnboarding,
    TenantRegistry,
    UploadRequest,
)


class RecordingBackend:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def create_bucket(self, name: str) -> dict[str, Any]:
        self.calls.append(("create_bucket", name))
        return {"name": name}

    def presign_put(self, bucket: str, key: str, content_type: str, idempotency_key: str) -> dict[str, Any]:
        self.calls.append(("presign_put", bucket, key, content_type, idempotency_key))
        return {"url": "https://upload.example/signed"}

    def head_object(self, bucket: str, key: str) -> dict[str, Any]:
        self.calls.append(("head_object", bucket, key))
        return {"found": True}

    def publish(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("publish", payload))
        return {"accepted": True}


def test_suspended_tenant_is_not_queued_and_active_tenant_is() -> None:
    backend = RecordingBackend()
    registry = TenantRegistry()
    pipeline = AssetPipeline(backend, registry)
    pipeline.onboard(TenantOnboarding(tenant_id="acme-data"))
    ticket = pipeline.begin_upload(
        "acme-data", UploadRequest(filename="dashboard.png", content_type="image/png")
    )
    ready = AssetReady(asset_id=ticket.asset_id, object_key=ticket.object_key)

    registry.set_state("acme-data", AccountState.suspended)
    with pytest.raises(PermissionError):
        pipeline.enqueue_ready_asset("acme-data", ready)
    assert not any(call[0] == "publish" for call in backend.calls)

    registry.set_state("acme-data", AccountState.active)
    job_id = pipeline.enqueue_ready_asset("acme-data", ready)
    assert job_id == f"asset-{ticket.asset_id}"
    publish = next(call for call in backend.calls if call[0] == "publish")
    assert publish[1]["image"] == {
        "bucket": "tenant-acme-data-assets",
        "key": ticket.object_key,
    }
