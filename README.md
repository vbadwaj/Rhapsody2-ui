# Rhapsody2 UI

Web interface for saturation mutagenesis analysis (legacy UniProt lookups, custom PDB + Rhapsody2, and Diamond BLAST batching).

## Requirements

- Python 3.10+
- Node.js 20+ (for the frontend build)
- Redis and Celery (for long-running custom jobs)
- Rhapsody2 and Diamond tooling (configure paths in `.env.backend`)

## Quick start (development)

```bash
cp backend/.env.example .env.backend
# Edit .env.backend: DATA_ROOT, script paths, API_PORT, REDIS_URL, etc.

python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
export VITE_DEV_API_PROXY=http://127.0.0.1:$API_PORT   # set API_PORT in .env.backend first
npm ci && npm run dev
```

In another terminal, start Redis, Celery worker, and Celery beat per your deployment docs.

## Production (systemd)

See `deploy/systemd/INSTALL.txt`.

## Metrics (no database)

```bash
python3 scripts/aggregate_metrics.py --data-root ./data
```

Optional admin API: set `METRICS_TOKEN` in `.env.backend`, then `GET /api/admin/metrics` with header `X-Metrics-Token`.

## License

See LICENSE file. Third-party components (Mol*, Plotly, etc.) have their own licenses.
