# AgentFlow AI — Production Deployment Guide

## 1. Architecture Components

- **Frontend (`web`):** Next.js 15 App Router (`apps/web`), port `3000`
- **Backend (`api`):** FastAPI + Uvicorn + Official MCP SDK + LangGraph (`apps/api`), port `8000`
- **Workers (`worker`, `beat`):** Celery Worker + Celery Beat Scheduler (`apps/api/app/workers`)
- **Database (`postgres`):** Supabase PostgreSQL 16+ with Row-Level Security (`infra/supabase/0001_rls_policies.sql`)
- **Broker & Cache (`redis`):** Redis 7+

## 2. Environment Configuration

Copy `.env.example` to `.env` and populate production secrets:
- `DATABASE_URL`: Supabase PostgreSQL connection string (`postgresql+psycopg://...`)
- `AUTH_MODE=supabase` and `SUPABASE_JWT_SECRET`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`
- `ENCRYPTION_KEY`: Generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- `NVIDIA_API_KEY`: NVIDIA NIM API key for Nemotron models
- `GEMINI_API_KEY`: Optional secondary Gemini provider key
- `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`
- `OTEL_EXPORTER_OTLP_ENDPOINT`: OpenTelemetry collector HTTP endpoint (optional)
- `GITHUB_TOKEN`, `GOOGLE_ACCESS_TOKEN`: Optional live integration tokens (configured per-workspace in encrypted DB storage or environment)

Never commit `.env`, API keys, or access tokens.

## 3. Docker Compose Deployment

```bash
cp .env.example .env
# Edit .env with production secrets
docker compose up --build -d
```

Database schema migrations run automatically on API container startup (`alembic upgrade head`), and PostgreSQL RLS policies are applied via `alembic` and `infra/supabase/0001_rls_policies.sql`.

## 4. Cloud Deployment (Vercel + Render/Railway/Fly + Supabase)

1. **Supabase:** Create project, apply schema via `alembic upgrade head` against Supabase direct Postgres URI, verify RLS via `infra/supabase/0001_rls_policies.sql`, and enable Supabase Auth.
2. **Backend & Celery Worker/Beat:** Deploy `infra/docker/Dockerfile.api` and `infra/docker/Dockerfile.worker` with managed Redis (Upstash/Redis Cloud) and environment variables.
3. **Frontend:** Deploy `apps/web` to Vercel with `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY`.
