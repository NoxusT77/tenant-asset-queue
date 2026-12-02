from __future__ import annotations

import argparse
from typing import Any

from .infrai_client import InfraiClient


def run_batch(client: InfraiClient, batch_size: int = 10) -> list[dict[str, Any]]:
    consumed = client.consume(batch_size)
    results: list[dict[str, Any]] = []
    for message in consumed.get("messages", []):
        payload = message["payload"]
        processed = client.process_image(payload["image"], payload["job_id"])
        results.append(
            {
                "job_id": payload["job_id"],
                "tenant_id": payload["tenant_id"],
                "asset_id": payload["asset_id"],
                "output": processed,
            }
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Consume queued tenant image jobs")
    parser.add_argument("--batch-size", type=int, default=10)
    args = parser.parse_args()
    for result in run_batch(InfraiClient(), args.batch_size):
        print(result)


if __name__ == "__main__":
    main()
