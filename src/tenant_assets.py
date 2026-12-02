from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class AccountState(str, Enum):
    active = "active"
    suspended = "suspended"


class TenantOnboarding(BaseModel):
    tenant_id: str = Field(pattern=r"^[a-z0-9-]{3,40}$")


class UploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=180)
    content_type: str = Field(pattern=r"^image/")


class UploadTicket(BaseModel):
    asset_id: str
    object_key: str
    upload_url: str
    method: str = "PUT"


class AssetReady(BaseModel):
    asset_id: str
    object_key: str


class TenantRegistry:
    def __init__(self) -> None:
        self._states: dict[str, AccountState] = {}

    def onboard(self, tenant_id: str) -> None:
        self._states[tenant_id] = AccountState.active

    def set_state(self, tenant_id: str, state: AccountState) -> None:
        if tenant_id not in self._states:
            raise KeyError(tenant_id)
        self._states[tenant_id] = state

    def accepts_uploads(self, tenant_id: str) -> bool:
        return self._states.get(tenant_id) == AccountState.active


def bucket_for(tenant_id: str) -> str:
    return f"tenant-{tenant_id}-assets"


class AssetPipeline:
    def __init__(self, backend: Any, registry: TenantRegistry) -> None:
        self.backend = backend
        self.registry = registry

    def onboard(self, request: TenantOnboarding) -> None:
        self.backend.create_bucket(bucket_for(request.tenant_id))
        self.registry.onboard(request.tenant_id)

    def begin_upload(self, tenant_id: str, request: UploadRequest) -> UploadTicket:
        if not self.registry.accepts_uploads(tenant_id):
            raise PermissionError("account does not accept uploads")
        asset_id = uuid4().hex
        suffix = request.filename.rsplit(".", 1)[-1].lower()
        object_key = f"incoming/{asset_id}.{suffix}"
        signed = self.backend.presign_put(
            bucket_for(tenant_id), object_key, request.content_type, asset_id
        )
        return UploadTicket(
            asset_id=asset_id,
            object_key=object_key,
            upload_url=signed["url"],
        )

    def enqueue_ready_asset(self, tenant_id: str, ready: AssetReady) -> str:
        if not self.registry.accepts_uploads(tenant_id):
            raise PermissionError("account does not accept uploads")
        bucket = bucket_for(tenant_id)
        if not self.backend.head_object(bucket, ready.object_key).get("found", False):
            raise FileNotFoundError(ready.object_key)
        job_id = f"asset-{ready.asset_id}"
        self.backend.publish(
            {
                "job_id": job_id,
                "tenant_id": tenant_id,
                "asset_id": ready.asset_id,
                "image": {"bucket": bucket, "key": ready.object_key},
            }
        )
        return job_id
