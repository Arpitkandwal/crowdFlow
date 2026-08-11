# Deployment

This document covers running the prototype for a demo/evaluation. It is **not** a
production hardening guide — see [limitations.md](limitations.md) for what's missing before
any real-world use (auth, persistence, audit logging, etc.).

## Local (development)

See the top-level [README.md](../README.md) — `uvicorn app.main:app --reload` for the
backend, `npm run dev` for the frontend. This is the recommended way to evaluate the system.

## Single-machine "production-ish" run

Backend, without reload, bound to all interfaces:

```bash
source .venv/bin/activate
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

**Important:** `AppState` (in `backend/app/state.py`) is an in-process singleton. Running
more than one `--workers` process means each worker has its **own** independent venue state,
zone history, and recommendation store — a request handled by worker A won't see data written
by worker B, and WebSocket clients only see broadcasts from whichever worker they connected
to. Keep `--workers 1` until state is moved to a shared backing store (see limitations.md).

Frontend, built as static assets and served by any static file server / reverse proxy:

```bash
cd frontend
npm run build   # outputs frontend/dist/
```

Serve `frontend/dist/` behind a reverse proxy (e.g. nginx) that also proxies `/api/*`
(including WebSocket upgrades — set `proxy_set_header Upgrade`/`Connection` for `/api/v1/ws/updates`)
to the backend, mirroring what `vite.config.ts`'s dev proxy does.

## Environment configuration

See the README's environment variable table. For a non-demo venue: set `VENUE_CONFIG_PATH`
and `THRESHOLDS_CONFIG_PATH` to reviewed, venue-specific files (validate the venue file first
with `scripts/validate_venue.py`), and set `MODEL_PROVIDER=ultralytics` with a verified,
license-compliant `MODEL_NAME` — see [model-card.md](model-card.md).

## Secrets

`HF_TOKEN`, if set, is read only server-side, is never logged (`Settings.hf_token` has
`repr=False` and `masked_hf_token()` is the only method that surfaces any part of it), and is
never sent to the frontend. Don't put it in a frontend `.env` file — the frontend has no
concept of it.

## What this deployment guide deliberately does not cover

Container images, orchestration manifests, TLS termination, horizontal scaling, database
provisioning, and CI/CD — none of these were built as part of this MVP scope (the brief's
"do not make broad unrelated changes" and phase ordering excluded infrastructure work from
Phases 1–7). Adding them is a reasonable next step once the in-memory single-process
limitation above is addressed first.
