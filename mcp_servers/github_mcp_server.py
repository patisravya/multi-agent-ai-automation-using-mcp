"""GitHub MCP Server supporting genuine GitHub REST API calls and clearly labeled dev mock mode."""

from __future__ import annotations

import argparse
import json
import os
from typing import Any

import httpx
from mcp.server import MCPServer

mcp_server = MCPServer(
    name="github-mcp",
    title="GitHub MCP Server",
    description="MCP integration for GitHub repositories, issues, pull requests, and code search.",
    version="0.1.0",
)

GITHUB_API_BASE = "https://api.github.com"


def _github_token() -> str:
    if os.environ.get("AGENTFLOW_FORCE_MOCK", "").lower() == "true":
        return ""
    return os.environ.get("GITHUB_TOKEN", "").strip()


def _headers(token: str) -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "AgentFlow-AI-MCP/0.1",
    }


@mcp_server.tool(
    name="list_repositories",
    description="List GitHub repositories for an organization/user or the authenticated account.",
)
async def list_repositories(owner: str | None = None, limit: int = 10) -> dict[str, Any]:
    token = _github_token()
    safe_limit = max(1, min(limit, 50))
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "warning": "GITHUB_TOKEN not configured; returning development mock repositories.",
            "repositories": [
                {
                    "full_name": f"{owner or 'agentflow-demo'}/automation-core",
                    "private": False,
                    "default_branch": "main",
                    "open_issues_count": 3,
                },
                {
                    "full_name": f"{owner or 'agentflow-demo'}/mcp-connectors",
                    "private": True,
                    "default_branch": "main",
                    "open_issues_count": 1,
                },
            ][:safe_limit],
        }

    url = (
        f"{GITHUB_API_BASE}/users/{owner}/repos?per_page={safe_limit}"
        if owner
        else f"{GITHUB_API_BASE}/user/repos?per_page={safe_limit}&sort=updated"
    )
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url, headers=_headers(token))
        resp.raise_for_status()
        items = resp.json()
    return {
        "is_mock": False,
        "mode": "live",
        "repositories": [
            {
                "full_name": r["full_name"],
                "private": r["private"],
                "default_branch": r.get("default_branch"),
                "open_issues_count": r.get("open_issues_count", 0),
                "html_url": r.get("html_url"),
            }
            for r in items
        ],
    }


@mcp_server.tool(
    name="get_issue",
    description="Fetch details for a specific GitHub issue.",
)
async def get_issue(owner: str, repo: str, issue_number: int) -> dict[str, Any]:
    token = _github_token()
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "warning": "GITHUB_TOKEN not configured; returning development mock issue.",
            "issue": {
                "number": issue_number,
                "repository": f"{owner}/{repo}",
                "title": f"[Mock] Issue #{issue_number} in {repo}",
                "state": "open",
                "body": "Mock issue payload generated because GITHUB_TOKEN is not set.",
                "labels": ["triage"],
            },
        }

    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues/{issue_number}"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url, headers=_headers(token))
        resp.raise_for_status()
        data = resp.json()
    return {
        "is_mock": False,
        "mode": "live",
        "issue": {
            "number": data["number"],
            "title": data["title"],
            "state": data["state"],
            "body": data.get("body", ""),
            "html_url": data.get("html_url"),
            "labels": [lbl["name"] for lbl in data.get("labels", [])],
        },
    }


@mcp_server.tool(
    name="list_pull_requests",
    description="List pull requests for a GitHub repository.",
)
async def list_pull_requests(owner: str, repo: str, state: str = "open") -> dict[str, Any]:
    token = _github_token()
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "warning": "GITHUB_TOKEN not configured; returning development mock pull requests.",
            "pull_requests": [
                {
                    "number": 42,
                    "title": "feat: add streamable HTTP MCP health check",
                    "state": state,
                    "user": "dev-bot",
                }
            ],
        }

    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/pulls?state={state}&per_page=20"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url, headers=_headers(token))
        resp.raise_for_status()
        items = resp.json()
    return {
        "is_mock": False,
        "mode": "live",
        "pull_requests": [
            {
                "number": pr["number"],
                "title": pr["title"],
                "state": pr["state"],
                "user": pr.get("user", {}).get("login"),
                "html_url": pr.get("html_url"),
            }
            for pr in items
        ],
    }


@mcp_server.tool(
    name="search_code",
    description="Search code across GitHub repositories using GitHub search syntax.",
)
async def search_code(query: str, limit: int = 10) -> dict[str, Any]:
    token = _github_token()
    safe_limit = max(1, min(limit, 30))
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "warning": "GITHUB_TOKEN not configured; returning development mock search hits.",
            "query": query,
            "items": [
                {
                    "repository": "agentflow-demo/automation-core",
                    "path": "src/orchestrator.py",
                    "name": "orchestrator.py",
                }
            ][:safe_limit],
        }

    url = f"{GITHUB_API_BASE}/search/code"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url, params={"q": query, "per_page": safe_limit}, headers=_headers(token))
        resp.raise_for_status()
        data = resp.json()
    return {
        "is_mock": False,
        "mode": "live",
        "total_count": data.get("total_count", 0),
        "items": [
            {
                "repository": item.get("repository", {}).get("full_name"),
                "path": item.get("path"),
                "name": item.get("name"),
                "html_url": item.get("html_url"),
            }
            for item in data.get("items", [])
        ],
    }


@mcp_server.tool(
    name="create_issue",
    description="Create a new GitHub issue in a repository (controlled write operation).",
)
async def create_issue(owner: str, repo: str, title: str, body: str = "") -> dict[str, Any]:
    token = _github_token()
    if not token:
        return {
            "is_mock": True,
            "mode": "development_mock",
            "warning": "GITHUB_TOKEN not configured; simulated mock issue creation only.",
            "issue": {
                "number": 999,
                "repository": f"{owner}/{repo}",
                "title": title,
                "body": body,
                "state": "open",
            },
        }

    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, json={"title": title, "body": body}, headers=_headers(token))
        resp.raise_for_status()
        data = resp.json()
    return {
        "is_mock": False,
        "mode": "live",
        "issue": {
            "number": data["number"],
            "title": data["title"],
            "state": data["state"],
            "html_url": data.get("html_url"),
        },
    }


@mcp_server.resource("github://integration/status")
def integration_status_resource() -> str:
    has_token = bool(_github_token())
    return json.dumps(
        {
            "provider": "github",
            "mode": "live" if has_token else "development_mock",
            "is_mock": not has_token,
        }
    )


@mcp_server.prompt(name="pr_review_prompt")
def pr_review_prompt(owner: str, repo: str, pr_number: int) -> str:
    return f"Review pull request #{pr_number} in {owner}/{repo} for correctness, security, and test coverage."


def main() -> None:
    parser = argparse.ArgumentParser(description="Run GitHub MCP Server")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8102)
    args = parser.parse_args()

    if args.transport == "streamable-http":
        import uvicorn

        app = mcp_server.streamable_http_app()
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    else:
        mcp_server.run(transport="stdio")


if __name__ == "__main__":
    main()
