from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx


@dataclass(frozen=True)
class InfraiError(Exception):
    code: str
    detail: dict[str, Any]
    status_code: int

    def __str__(self) -> str:
        return f"{self.code}: {self.detail.get('message', 'request rejected')}"


class InfraiClient:
    """Small REST client shared by the upload API and queue worker."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://api.infrai.cc",
        transport: httpx.BaseTransport | None = None,
        queue: str | None = None,
    ) -> None:
        self.api_key = api_key or os.environ["INFRAI_API_KEY"]
        self.base_url = base_url.rstrip("/")
        self.queue = queue or os.environ.get("INFRAI_QUEUE", "tenant-images")
        self.http = httpx.Client(transport=transport, timeout=30.0)

    def call(self, method: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(4):
            response = self.http.request(
                method=method,
                url=self.base_url + path,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=body,
            )
            try:
                envelope = response.json()
            except ValueError:
                response.raise_for_status()
                raise RuntimeError("Infrai returned a non-JSON response")

            if response.status_code == 429 and attempt < 3:
                retry_after = response.headers.get("Retry-After")
                delay = float(retry_after) if retry_after else 0.25 * (2**attempt)
                time.sleep(delay)
                continue

            if not envelope.get("ok"):
                detail = envelope.get("error") or {}
                raise InfraiError(
                    code=detail.get("code", "INFRAI_REQUEST_REJECTED"),
                    detail=detail,
                    status_code=response.status_code,
                )
            if response.status_code >= 500:
                response.raise_for_status()
            return envelope.get("data") or {}
        raise RuntimeError("retry budget exhausted")

    def create_bucket(self, name: str) -> dict[str, Any]:
        return self.call("POST", "/v1/storage/bucket/create", {"name": name})

    def presign_put(
        self, bucket: str, key: str, content_type: str, idempotency_key: str
    ) -> dict[str, Any]:
        path = f"/v1/storage/object/presign/{quote(bucket, safe='')}/{quote(key, safe='')}"
        return self.call(
            "POST",
            path,
            {
                "op": "put",
                "expires_seconds": 600,
                "content_type": content_type,
                "idempotency_key": idempotency_key,
            },
        )

    def head_object(self, bucket: str, key: str) -> dict[str, Any]:
        path = f"/v1/storage/object/head/{quote(bucket, safe='')}/{quote(key, safe='')}"
        return self.call("GET", path, {})

    def publish(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.call(
            "POST", "/v1/queue/publish", {"queue": self.queue, "payload": payload}
        )

    def consume(self, batch_size: int) -> dict[str, Any]:
        return self.call(
            "POST",
            "/v1/queue/consume",
            {"queue": self.queue, "max_messages": batch_size, "visibility_timeout": 120},
        )

    def process_image(
        self, image: dict[str, str], operation_id: str
    ) -> dict[str, Any]:
        return self.call(
            "POST",
            "/v1/image/process",
            {
                "image": image,
                "ops": [
                    {
                        "op": "resize",
                        "width": 1600,
                        "height": 1600,
                        "fit": "inside",
                        "enlarge": False,
                    }
                ],
                "format": "webp",
                "store": True,
                "idempotency_key": operation_id,
            },
        )
