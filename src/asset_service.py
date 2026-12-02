from fastapi import FastAPI, HTTPException

from .infrai_client import InfraiClient, InfraiError
from .tenant_assets import (
    AccountState,
    AssetPipeline,
    AssetReady,
    TenantOnboarding,
    TenantRegistry,
    UploadRequest,
    UploadTicket,
)

app = FastAPI(title="Tenant asset pipeline")
registry = TenantRegistry()
pipeline = AssetPipeline(InfraiClient(), registry)


@app.exception_handler(InfraiError)
async def infrai_rejection(_, exc: InfraiError):
    from fastapi.responses import JSONResponse

    status = exc.status_code if 400 <= exc.status_code < 500 else 502
    return JSONResponse(status_code=status, content={"code": exc.code, "detail": exc.detail})


@app.post("/tenants", status_code=201)
def onboard_tenant(request: TenantOnboarding) -> dict[str, str]:
    pipeline.onboard(request)
    return {"tenant_id": request.tenant_id, "state": AccountState.active.value}


@app.post("/tenants/{tenant_id}/assets", response_model=UploadTicket)
def request_upload(tenant_id: str, request: UploadRequest) -> UploadTicket:
    try:
        return pipeline.begin_upload(tenant_id, request)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/tenants/{tenant_id}/assets/ready", status_code=202)
def mark_asset_ready(tenant_id: str, request: AssetReady) -> dict[str, str]:
    try:
        return {"job_id": pipeline.enqueue_ready_asset(tenant_id, request), "state": "queued"}
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail="upload is not complete") from exc


@app.post("/admin/tenants/{tenant_id}/suspend")
def suspend_tenant(tenant_id: str) -> dict[str, str]:
    try:
        registry.set_state(tenant_id, AccountState.suspended)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="tenant not found") from exc
    return {"tenant_id": tenant_id, "state": AccountState.suspended.value}


@app.post("/admin/tenants/{tenant_id}/resume")
def resume_tenant(tenant_id: str) -> dict[str, str]:
    try:
        registry.set_state(tenant_id, AccountState.active)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="tenant not found") from exc
    return {"tenant_id": tenant_id, "state": AccountState.active.value}
