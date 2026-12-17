"""Google Calendar MCP Server supporting genuine Calendar API v3 and clearly labeled dev mock mode."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from mcp.server import MCPServer

mcp_server = MCPServer(
    name="gcalendar-mcp",
    title="Google Calendar MCP Server",
    description="MCP integration for listing events, checking availability, and creating/updating calendar events.",
    version="0.1.0",
)

GCAL_API_BASE = "https://www.googleapis.com/calendar/v3"


def _gcal_token() -> str:
    if os.environ.get("AGENTFLOW_FORCE_MOCK", "").lower() == "true":
        return ""
    return (
        os.environ.get("GCALENDAR_ACCESS_TOKEN") or os.environ.get("GOOGLE_ACCESS_TOKEN") or ""
    ).strip()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


@mcp_server.tool(
    name="list_events",
    description="List upcoming events on the primary Google Calendar.",
)
async def list_events(calendar_id: str = "primary", max_results: int = 10) -> dict[str, Any]:
    token = _gcal_token()
    limit = max(1, min(max_results, 50))
    now_iso = datetime.now(timezone.utc).isoformat()
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "warning": "GOOGLE_ACCESS_TOKEN / GCALENDAR_ACCESS_TOKEN not configured; returning mock events.",
            "events": [
                {
                    "id": "evt-mock-1",
                    "summary": "AgentFlow Architecture Review",
                    "start": now_iso,
                    "end": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                }
            ][:limit],
        }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            f"{GCAL_API_BASE}/calendars/{calendar_id}/events",
            params={"maxResults": limit, "timeMin": now_iso, "singleEvents": "true", "orderBy": "startTime"},
            headers=_headers(token),
        )
        resp.raise_for_status()
        data = resp.json()
    return {"is_mock": False, "mode": "live", "events": data.get("items", [])}


@mcp_server.tool(
    name="find_free_slots",
    description="Query free/busy availability slots for the primary calendar.",
)
async def find_free_slots(hours_ahead: int = 24) -> dict[str, Any]:
    token = _gcal_token()
    now = datetime.now(timezone.utc)
    end = now + timedelta(hours=max(1, min(hours_ahead, 168)))
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "free_slots": [
                {
                    "start": (now + timedelta(hours=2)).isoformat(),
                    "end": (now + timedelta(hours=3)).isoformat(),
                }
            ],
        }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{GCAL_API_BASE}/freeBusy",
            json={"timeMin": now.isoformat(), "timeMax": end.isoformat(), "items": [{"id": "primary"}]},
            headers=_headers(token),
        )
        resp.raise_for_status()
        data = resp.json()
    return {"is_mock": False, "mode": "live", "freeBusy": data}


@mcp_server.tool(
    name="create_event",
    description="Create a calendar event (controlled write operation requiring approval).",
)
async def create_event(
    summary: str,
    start_iso: str,
    end_iso: str,
    description: str = "",
    calendar_id: str = "primary",
) -> dict[str, Any]:
    token = _gcal_token()
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "event": {
                "id": "evt-mock-new",
                "summary": summary,
                "start": start_iso,
                "end": end_iso,
                "description": description,
            },
        }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{GCAL_API_BASE}/calendars/{calendar_id}/events",
            json={
                "summary": summary,
                "description": description,
                "start": {"dateTime": start_iso},
                "end": {"dateTime": end_iso},
            },
            headers=_headers(token),
        )
        resp.raise_for_status()
        data = resp.json()
    return {"is_mock": False, "mode": "live", "event": data}


@mcp_server.resource("gcalendar://integration/status")
def gcal_status_resource() -> str:
    has_token = bool(_gcal_token())
    return json.dumps({"provider": "google_calendar", "is_mock": not has_token})


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Google Calendar MCP Server")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8104)
    args = parser.parse_args()

    if args.transport == "streamable-http":
        import uvicorn

        uvicorn.run(mcp_server.streamable_http_app(), host=args.host, port=args.port, log_level="warning")
    else:
        mcp_server.run(transport="stdio")


if __name__ == "__main__":
    main()
