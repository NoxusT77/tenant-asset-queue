import json

import httpx

from src.infrai_client import InfraiClient


def test_publish_and_consume_use_the_same_configured_queue() -> None:
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"ok": True, "data": {}})

    client = InfraiClient(
        api_key="test", queue="image-jobs", transport=httpx.MockTransport(respond)
    )
    payload = {"job_id": "asset-test"}
    client.publish(payload)
    client.consume(3)
    assert requests == [
        ("/v1/queue/publish", {"queue": "image-jobs", "payload": payload}),
        (
            "/v1/queue/consume",
            {"queue": "image-jobs", "max_messages": 3, "visibility_timeout": 120},
        ),
    ]
