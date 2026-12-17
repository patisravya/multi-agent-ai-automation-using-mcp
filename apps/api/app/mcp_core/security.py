"""Transport security validation and deterministic tool risk classification for MCP."""

import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

ALLOWED_STDIO_EXECUTABLES = {
    "python",
    "python3",
    "python.exe",
    "python3.exe",
    "uv",
    "uv.exe",
    "uvx",
    "uvx.exe",
    "node",
    "node.exe",
    "npx",
    "npx.cmd",
}

DANGEROUS_SHELL_TOKENS = re.compile(r"[;&|`$<>]")

RESTRICTED_PREFIXES = (
    "drop_",
    "destroy_",
    "purge_",
    "wipe_",
    "revoke_all",
    "execute_shell",
    "run_shell",
    "admin_",
)

READ_ONLY_PREFIXES = (
    "list_",
    "get_",
    "read_",
    "search_",
    "find_",
    "fetch_",
    "inspect_",
    "status_",
    "check_",
    "view_",
)


def validate_mcp_transport_target(
    transport: str,
    endpoint_or_command: str,
    args: list[str] | None = None,
) -> None:
    """Validate MCP server transport parameters to mitigate command injection and SSRF."""
    target = endpoint_or_command.strip()
    if not target:
        raise ValueError("MCP endpoint or command cannot be empty")

    if transport == "stdio":
        if DANGEROUS_SHELL_TOKENS.search(target):
            raise ValueError("STDIO command contains disallowed shell metacharacters")
        exe_name = Path(target).name.lower()
        current_exe = Path(sys.executable).resolve()
        try:
            is_current_python = Path(target).resolve() == current_exe
        except OSError:
            is_current_python = False

        if not is_current_python and exe_name not in ALLOWED_STDIO_EXECUTABLES:
            raise ValueError(
                f"STDIO executable '{exe_name}' is not in the allowlist: {sorted(ALLOWED_STDIO_EXECUTABLES)}"
            )
        for arg in args or []:
            if DANGEROUS_SHELL_TOKENS.search(arg):
                raise ValueError("STDIO argument contains disallowed shell metacharacters")
        return

    if transport == "streamable_http":
        parsed = urlparse(target)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Streamable HTTP endpoint must be a valid http:// or https:// URL")
        host = (parsed.hostname or "").lower()
        if host in ("169.254.169.254", "metadata.google.internal"):
            raise ValueError("Access to cloud metadata endpoints is blocked")
        return

    raise ValueError(f"Unsupported MCP transport '{transport}'. Use 'stdio' or 'streamable_http'.")


def classify_tool_risk(tool_name: str, description: str = "") -> str:
    """Classify an MCP tool into READ_ONLY, CONTROLLED_WRITE, or RESTRICTED."""
    lowered = tool_name.strip().lower()
    desc_lower = description.lower()

    if any(lowered.startswith(prefix) for prefix in RESTRICTED_PREFIXES):
        return "RESTRICTED"
    if "irreversible" in desc_lower or "destroy" in desc_lower:
        return "RESTRICTED"
    if any(lowered.startswith(prefix) for prefix in READ_ONLY_PREFIXES):
        return "READ_ONLY"
    return "CONTROLLED_WRITE"


def build_safe_stdio_env(credentials: dict[str, str], extra_env: dict[str, str] | None = None) -> dict[str, str]:
    """Build subprocess environment variables for STDIO MCP servers without leaking unrelated secrets."""
    safe_env: dict[str, str] = {}
    for key in ("PATH", "PATHEXT", "SYSTEMROOT", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE", "PYTHONPATH"):
        val = os.environ.get(key)
        if val is not None:
            safe_env[key] = val

    for k, v in (extra_env or {}).items():
        if v is not None:
            safe_env[str(k)] = str(v)
    for k, v in credentials.items():
        if v is not None:
            safe_env[str(k)] = str(v)
    return safe_env
