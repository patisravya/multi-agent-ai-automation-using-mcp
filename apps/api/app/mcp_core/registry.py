"""Built-in MCP Integration Registry resolving preset STDIO/HTTP server configs."""

import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
MCP_SERVERS_DIR = REPO_ROOT / "mcp_servers"


def build_preset_server_config(
    preset_id: str,
    workspace_id: str,
    database_url: str,
    credentials: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Return transport, command, args, env, and mock-mode metadata for a Marketplace preset."""
    creds = {k: v for k, v in (credentials or {}).items() if v}

    if preset_id == "agentflow-mcp":
        script = str((MCP_SERVERS_DIR / "agentflow_mcp_server.py").resolve())
        return {
            "name": "AgentFlow Built-in MCP",
            "provider": "agentflow",
            "transport": "stdio",
            "endpoint_or_command": sys.executable,
            "args": [script, "--transport", "stdio"],
            "config": {
                "preset_id": "agentflow-mcp",
                "env_vars": {
                    "AGENTFLOW_DATABASE_URL": database_url,
                    "AGENTFLOW_WORKSPACE_ID": workspace_id,
                },
            },
            "credentials": {},
            "is_mock": False,
        }

    if preset_id == "github-mcp":
        script = str((MCP_SERVERS_DIR / "github_mcp_server.py").resolve())
        effective_token = creds.get("GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN", "").strip()
        if effective_token and "GITHUB_TOKEN" not in creds:
            creds["GITHUB_TOKEN"] = effective_token
        return {
            "name": "GitHub MCP",
            "provider": "github",
            "transport": "stdio",
            "endpoint_or_command": sys.executable,
            "args": [script, "--transport", "stdio"],
            "config": {
                "preset_id": "github-mcp",
                "env_vars": {},
            },
            "credentials": creds,
            "is_mock": not bool(effective_token),
        }

    if preset_id == "gmail-mcp":
        script = str((MCP_SERVERS_DIR / "gmail_mcp_server.py").resolve())
        effective_token = (
            creds.get("GMAIL_ACCESS_TOKEN")
            or creds.get("GOOGLE_ACCESS_TOKEN")
            or os.environ.get("GMAIL_ACCESS_TOKEN", "").strip()
        )
        if effective_token and "GMAIL_ACCESS_TOKEN" not in creds:
            creds["GMAIL_ACCESS_TOKEN"] = effective_token
        return {
            "name": "Gmail MCP",
            "provider": "google_gmail",
            "transport": "stdio",
            "endpoint_or_command": sys.executable,
            "args": [script, "--transport", "stdio"],
            "config": {"preset_id": "gmail-mcp", "env_vars": {}},
            "credentials": creds,
            "is_mock": not bool(effective_token),
        }

    if preset_id == "gcalendar-mcp":
        script = str((MCP_SERVERS_DIR / "gcalendar_mcp_server.py").resolve())
        effective_token = (
            creds.get("GCALENDAR_ACCESS_TOKEN")
            or creds.get("GOOGLE_ACCESS_TOKEN")
            or os.environ.get("GCALENDAR_ACCESS_TOKEN", "").strip()
        )
        if effective_token and "GCALENDAR_ACCESS_TOKEN" not in creds:
            creds["GCALENDAR_ACCESS_TOKEN"] = effective_token
        return {
            "name": "Google Calendar MCP",
            "provider": "google_calendar",
            "transport": "stdio",
            "endpoint_or_command": sys.executable,
            "args": [script, "--transport", "stdio"],
            "config": {"preset_id": "gcalendar-mcp", "env_vars": {}},
            "credentials": creds,
            "is_mock": not bool(effective_token),
        }

    raise ValueError(f"Preset '{preset_id}' is not yet available for one-click connection")
