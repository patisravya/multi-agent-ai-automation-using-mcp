# AgentFlow AI

**Connect. Orchestrate. Automate. Evolve.**

AgentFlow AI is a production-style AI Agent Orchestration, Model Context Protocol (MCP), and Intelligent Workflow Automation platform.

## Architecture & Tech Stack

- **Frontend (`apps/web`):** Next.js 15, React 19, TypeScript, Tailwind CSS, XYFlow (`@xyflow/react`), TanStack Query, Recharts, Lucide Icons, self-hosted Inter font
- **Backend (`apps/api`):** Python 3.14, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, OpenTelemetry
- **AI & Orchestration:** LangGraph, NVIDIA NIM (Nemotron primary), Google Gemini (secondary), DeepEval, deterministic `PolicyEngine`
- **MCP Infrastructure (`mcp_servers/`):** Official MCP Python SDK (`mcp`), STDIO & Streamable HTTP transports, custom AgentFlow MCP Server (`create_workflow`, `list_workflows`, `execute_workflow`, `get_execution_status`, `pause_execution`, `get_execution_report`), GitHub MCP, Gmail MCP, Google Calendar MCP
- **Database & Workers:** Supabase PostgreSQL (17 tables + Row-Level Security policies), Supabase Auth (plus local signed-JWT dev mode), Redis, Celery Worker & Celery Beat, Docker Compose

## Quick Start (Local Development)

### 1. Environment Configuration
Copy `.env.example` to `.env` (and optionally `apps/web/.env.example` to `apps/web/.env.local`). Never commit `.env` or secret tokens.

### 2. Backend (`apps/api`)
```powershell
cd apps/api
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

Run Celery Worker & Beat (with Redis running):
```powershell
cd apps/api
.\.venv\Scripts\celery.exe -A app.workers.celery_app:celery_app worker --loglevel=info
.\.venv\Scripts\celery.exe -A app.workers.celery_app:celery_app beat --loglevel=info
```

### 3. Frontend (`apps/web`)
```powershell
pnpm --dir apps\web install
pnpm --dir apps\web build
pnpm --dir apps\web start
```

### 4. Docker Compose (Full Stack)
See [docs/deployment.md](docs/deployment.md) and [docker-compose.yml](docker-compose.yml):
```bash
docker compose up --build -d
```

## Verification & Tests

Run full backend test suite (unit, API integration, MCP STDIO & Streamable HTTP protocol, LangGraph & DeepEval, workflow DAG & execution, security hardening & isolation):
```powershell
cd apps/api
.\.venv\Scripts\python.exe -m pytest -v
```

Run frontend typecheck, production build, and live E2E verification:
```powershell
pnpm --dir apps\web typecheck
pnpm --dir apps\web build
node apps/web/e2e/verify_live_stack.mjs
```
