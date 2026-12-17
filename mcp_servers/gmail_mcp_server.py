"""Gmail MCP Server supporting genuine Gmail REST API v1 and clearly labeled dev mock mode."""

from __future__ import annotations

import argparse
import base64
import json
import os
from email.message import EmailMessage
from typing import Any

import httpx
from mcp.server import MCPServer

mcp_server = MCPServer(
    name="gmail-mcp",
    title="Gmail MCP Server",
    description="MCP integration for searching, reading, drafting, and sending Gmail messages.",
    version="0.1.0",
)

GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


def _gmail_token() -> str:
    if os.environ.get("AGENTFLOW_FORCE_MOCK", "").lower() == "true":
        return ""
    return (
        os.environ.get("GMAIL_ACCESS_TOKEN") or os.environ.get("GOOGLE_ACCESS_TOKEN") or ""
    ).strip()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


@mcp_server.tool(
    name="search_messages",
    description="Search Gmail messages using standard Gmail query syntax.",
)
async def search_messages(query: str = "in:inbox", max_results: int = 10) -> dict[str, Any]:
    token = _gmail_token()
    limit = max(1, min(max_results, 25))
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "warning": "GOOGLE_ACCESS_TOKEN / GMAIL_ACCESS_TOKEN not configured; returning mock messages.",
            "query": query,
            "messages": [
                {
                    "id": "msg-mock-101",
                    "threadId": "thr-mock-101",
                    "subject": "Weekly Engineering Automation Digest",
                    "from": "ops@agentflow.dev",
                    "snippet": "Summary of workflow executions and pending approvals.",
                }
            ][:limit],
        }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            f"{GMAIL_API_BASE}/messages",
            params={"q": query, "maxResults": limit},
            headers=_headers(token),
        )
        resp.raise_for_status()
        data = resp.json()
    return {
        "is_mock": False,
        "mode": "live",
        "messages": data.get("messages", []),
    }


@mcp_server.tool(
    name="read_thread",
    description="Read a Gmail thread by thread ID.",
)
async def read_thread(thread_id: str) -> dict[str, Any]:
    token = _gmail_token()
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "thread": {
                "id": thread_id,
                "messages": [
                    {
                        "id": "msg-mock-101",
                        "from": "ops@agentflow.dev",
                        "body": "Mock Gmail thread content generated for development testing.",
                    }
                ],
            },
        }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{GMAIL_API_BASE}/threads/{thread_id}", headers=_headers(token))
        resp.raise_for_status()
        data = resp.json()
    return {"is_mock": False, "mode": "live", "thread": data}


@mcp_server.tool(
    name="create_draft",
    description="Create a Gmail draft message (controlled write operation).",
)
async def create_draft(to: str, subject: str, body: str) -> dict[str, Any]:
    token = _gmail_token()
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "draft": {"id": "draft-mock-1", "to": to, "subject": subject, "body": body},
        }

    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{GMAIL_API_BASE}/drafts",
            json={"message": {"raw": raw}},
            headers=_headers(token),
        )
        resp.raise_for_status()
        data = resp.json()
    return {"is_mock": False, "mode": "live", "draft": data}


@mcp_server.tool(
    name="send_message",
    description="Send an email via Gmail (controlled write operation requiring approval).",
)
async def send_message(to: str, subject: str, body: str) -> dict[str, Any]:
    token = _gmail_token()
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "sent": {"id": "sent-mock-1", "to": to, "subject": subject, "status": "mock_sent"},
        }

    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{GMAIL_API_BASE}/messages/send",
            json={"raw": raw},
            headers=_headers(token),
        )
        resp.raise_for_status()
        data = resp.json()
    return {"is_mock": False, "mode": "live", "sent": data}


@mcp_server.resource("gmail://integration/status")
def gmail_status_resource() -> str:
    has_token = bool(_gmail_token())
    return json.dumps({"provider": "google_gmail", "is_mock": not has_token})


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Gmail MCP Server")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8103)
    args = parser.parse_args()

    if args.transport == "streamable-http":
        import uvicorn

        uvicorn.run(mcp_server.streamable_http_app(), host=args.host, port=args.port, log_level="warning")
    else:
        mcp_server.run(transport="stdio")


if __name__ == "__main__":
    main()
