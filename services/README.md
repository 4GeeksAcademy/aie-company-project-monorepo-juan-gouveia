# `services` folder

This folder contains **all the backend services** (APIs and background workers) related to the company for the cross-functional AI Engineering project.

Each subfolder inside `services/` must correspond to **one specific service** (for example: `admin-api`, `data-processor-worker`) and include its own technical and functional documentation.

- **Main purpose**: to centralize all the backend logic, APIs, and queue consumers that support the company's use cases.
- **Recommendation**: document in this file (or in sub-READMEs) the services you add, their objective, the technology used, and how to run them.

## Services

| Service | What it does |
|---|---|
| [`brasaland-api/`](./brasaland-api/README.md) | Brasaland's central API (FastAPI), organized by domain. It implements the `incidents` domain (incident CSV analysis and results export), the `suppliers` domain (supplier directory, with rate history and consolidated purchases) and the `inventory` domain (ingredient inventory), both in Supabase with SQLModel, like the incident manager, plus JWT authentication (`auth`, `users` and `profiles`, in TinyDB). |
| [`telemetry/`](./telemetry/README.md) | Analysis pipeline for the telemetry technical report (`analysis.py`, with Pandas): daily operational metrics over `telemetry_events`. It is a Python package (`brasaland-telemetry`) that the API installs in editable mode; it is not a service that runs on its own. |
| [`jobs/`](./jobs/README.md) | State control for scheduled jobs (`job_runner`, package `brasaland-jobs`): the `ops.job_runs` state machine, with `processing` as the lock and per-date idempotency. Used by the nightly telemetry script (`scripts/nightly_export.py`); it does not depend on the API. Its `Dockerfile` is the image of the `nightly-scheduler` service (supercronic). |
| [`tasks/`](./tasks/README.md) | Asynchronous task queue (package `brasaland-tasks`, ticket #DEV-55): the Celery application with Redis as broker and result backend, and the `default` and `dead_letter` queues. The worker is a process of its own, outside FastAPI. |

## Docker

The API runs in the `api` container: [`Dockerfile`](./Dockerfile) (Python 3.12 slim, `uv pip install -r requirements.txt` and Uvicorn with `--reload`). [`requirements.txt`](./requirements.txt) is generated from `brasaland-api/uv.lock`; its header explains how to regenerate it. Start it from the repository root with `docker compose up`; see [Running with Docker](../README.md#running-with-docker).

> _Spanish version: [README.es.md](./README.es.md)._
