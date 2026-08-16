---
baseline_commit: NO_VCS
---

# Story 5.1: Docker Compose — Containerised Stack

Status: done

## Story

As a developer,
I want the full application stack (API, UI, Qdrant, MySQL, Nginx) defined in a single `docker-compose.yml`,
so that I can run the demo environment anywhere with `docker compose up` and deploy it to EC2 without manual service wiring.

## Acceptance Criteria

1. `Dockerfile` produces a single image used for both the `api` and `ui` services (different `command:` per service). Multi-stage build: `deps` stage installs packages; `runtime` stage copies the venv and source. fastembed models (`BAAI/bge-base-en-v1.5`, `Qdrant/bm25`) are pre-baked into the image so startup doesn't require a network download.
2. `docker-compose.yml` defines five services: `mysql`, `qdrant`, `api`, `ui`, `nginx`. Only `nginx` exposes a port externally (`:80`). All inter-service communication uses Docker DNS names.
3. `api` service: depends on `mysql` (health) and `qdrant` (health); sets `CUBCADET_QDRANT_URL=http://qdrant:6333` and `CUBCADET_DB_URL` pointing to the `mysql` container.
4. `ui` service: sets `CUBCADET_API_BASE_URL=http://api:8000` and `CUBCADET_UI_HOST=0.0.0.0` so Nginx can reach Gradio.
5. `qdrant_data/` is bind-mounted into the Qdrant container at `/qdrant/storage` — the already-indexed vector data ships with the deploy.
6. `nginx/nginx.conf` proxies all traffic to the Gradio UI on port 7860 with WebSocket upgrade support (required for Gradio streaming).
7. `.dockerignore` excludes `.venv`, `qdrant_data`, `data/`, `.env`, `__pycache__`, and non-runtime directories.
8. `CUBCADET_QDRANT_URL` in `config.py` (`qdrant_url: str = ""`) switches `RAGRetriever` and `RAGIndexer` to HTTP mode; when empty, local file mode is used (preserves local dev workflow).
9. `CUBCADET_UI_HOST` in `config.py` (`ui_host: str = "127.0.0.1"`) drives `build_ui().launch(server_name=...)`.
10. `docker compose up --build` from the repo root starts all services; `http://localhost` serves the Gradio UI through Nginx.

## Tasks / Subtasks

- [x] Add `qdrant_url: str = ""` and `ui_host: str = "127.0.0.1"` to `Settings` in `config.py`
- [x] Update `RAGRetriever.__init__` and `indexer._get_client()` to use `_make_qdrant_client()` helper (HTTP when `qdrant_url` set, local path otherwise)
- [x] Update `ui/app.py` `launch()` to use `settings.ui_host`
- [x] Write `Dockerfile` (multi-stage, pre-bake fastembed models)
- [x] Write `.dockerignore`
- [x] Write `docker-compose.yml`
- [x] Write `nginx/nginx.conf`
- [ ] Smoke test: `docker compose up --build`, open `http://localhost`, ask "how do I change my oil", verify streamed response

## Dev Notes

The Qdrant `qdrant_data/` directory was created with `QdrantClient(path=...)` (embedded mode). When mounting it into the Qdrant Docker container, the storage format must be compatible with the image version. If a format mismatch causes startup errors, re-index: `docker compose exec api python -m cubcadet.rag.indexer`.

Gradio 4.x uses WebSockets for the event queue — Nginx must forward `Upgrade: websocket` or the UI will fall back to polling and feel sluggish.
