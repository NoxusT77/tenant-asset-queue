# Queue tenant images after upload

```bash
export INFRAI_API_KEY="your-key"
python -m pip install -r requirements.txt
uvicorn src.asset_service:app --reload
```

Set `INFRAI_QUEUE` to an existing queue name in both the service and worker environments; it defaults to `tenant-images`.

This service keeps image work off the upload request. Infrai supplies storage, processing, and the worker queue through a single `INFRAI_API_KEY` and the same base URL. The API returns a presigned PUT immediately; a separate readiness request checks the stored object and publishes a job.

## Run one asset through the pipeline

Create the tenant first. Onboarding creates its private asset bucket as a normal setup step.

```bash
curl -X POST http://127.0.0.1:8000/tenants \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme-data"}'

curl -X POST http://127.0.0.1:8000/tenants/acme-data/assets \
  -H 'Content-Type: application/json' \
  -d '{"filename":"dashboard.png","content_type":"image/png"}'
```

PUT the bytes to the returned `upload_url`, using the returned method. Then send the returned `asset_id` and `object_key` to the readiness endpoint:

```bash
curl -X POST http://127.0.0.1:8000/tenants/acme-data/assets/ready \
  -H 'Content-Type: application/json' \
  -d '{"asset_id":"<asset_id>","object_key":"<object_key>"}'

python -m src.queue_worker --batch-size 10
```

The readiness response is `{"job_id":"asset-<asset_id>","state":"queued"}`. The worker consumes that payload and passes its storage reference to `image.process`; the service does not download and re-upload the image.

## Lifecycle boundary

Tenant state is the business gate. `POST /admin/tenants/{tenant_id}/suspend` stops new upload tickets and new queue handoffs. `POST /admin/tenants/{tenant_id}/resume` reopens both paths. In a larger service, persist this small registry in the account database; it is in memory here to keep the queue decision visible.

The real gotcha is ordering: publish only after the client PUT has completed. This example makes that boundary explicit with `/assets/ready` and confirms the object through `storage.object.head`, branching on `found` before queue publication.

## One credential across the handoff

Both processes instantiate the same compact client. Every request sets its HTTP method, sends the bearer key from the environment, and decodes the `{ok, data, error, metadata}` envelope before interpreting status. Rate limiting uses bounded exponential backoff and honors `Retry-After`. Write calls carry a stable asset or job identifier so retries retain the same operation identity.

The incumbent `s3 + sharp worker + bullmq` stack would require three signups and three credential sets: cloud storage keys, the runtime or transform deployment credentials for Sharp, and a Redis provider endpoint and password for BullMQ. You would also write and operate the glue that downloads each S3 object into the Sharp worker and uploads the derivative. Here the queued payload carries the storage reference directly into processing behind one credential and one endpoint.

## Verify the decision

```bash
pytest -q
```

The focused test onboards `acme-data`, requests `dashboard.png`, suspends the account, and expects no queue publication. After resume, it expects exactly one job whose image reference points at that tenant's bucket and uploaded object key.

## Before you deploy: Tenant Asset Queue

The example above is intentionally minimal. A few things to wire up for real use: The details below apply to Tenant Asset Queue.

**Account & key**

**Tenant Asset Queue:** Sign in once at the [Infrai console](https://infrai.cc) for a key; the same key and wallet span every capability, from any language over HTTP. Top-ups, autorecharge and usage live in the docs: https://docs.infrai.cc.

**Tenant Asset Queue: Scheduled / background work**
- **Tenant Asset Queue:** Server-side jobs keep running and **consuming credit** — monitor `GET /v1/account/usage` and set an auto-recharge threshold.
- **Tenant Asset Queue:** Make handlers idempotent and use the queue's ack/retry so a redelivery doesn't double-process.

**Tenant Asset Queue: Storage**
- **Tenant Asset Queue:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Tenant Asset Queue:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.
