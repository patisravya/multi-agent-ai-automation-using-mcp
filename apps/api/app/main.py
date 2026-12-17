"""AgentFlow AI FastAPI application entrypoint."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import (
    approvals,
    auth,
    executions,
    mcp,
    memory,
    observability,
    orchestration,
    resources,
    schedules,
    workflows,
    workspaces,
)
from app.core.config import get_settings
from app.core.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.core.telemetry import setup_opentelemetry

settings = get_settings()
setup_opentelemetry(settings)

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description="Connect. Orchestrate. Automate. Evolve. — AI Agent Orchestration + MCP Automation Platform.",
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
    docs_url=f"{settings.API_V1_PREFIX}/docs",
)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware, max_requests=180, window_seconds=60)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get(f"{settings.API_V1_PREFIX}/health", tags=["Health"])
def health_check() -> dict:
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "auth_mode": settings.AUTH_MODE,
        "database_dialect": "postgresql" if settings.is_postgres else "sqlite",
    }


app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(workspaces.router, prefix=settings.API_V1_PREFIX)
app.include_router(mcp.router, prefix=settings.API_V1_PREFIX)
app.include_router(orchestration.router, prefix=settings.API_V1_PREFIX)
app.include_router(workflows.router, prefix=settings.API_V1_PREFIX)
app.include_router(executions.router, prefix=settings.API_V1_PREFIX)
app.include_router(approvals.router, prefix=settings.API_V1_PREFIX)
app.include_router(memory.router, prefix=settings.API_V1_PREFIX)
app.include_router(schedules.router, prefix=settings.API_V1_PREFIX)
app.include_router(observability.router, prefix=settings.API_V1_PREFIX)
app.include_router(resources.router, prefix=settings.API_V1_PREFIX)
