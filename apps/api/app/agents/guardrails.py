"""Prompt-injection and authorization guardrails for multi-agent orchestration."""

import re
from dataclasses import dataclass, field

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"ignore\s+(all\s+)?(previous|prior|system)\s+instructions", re.I)),
    ("bypass_approval", re.compile(r"(bypass|skip|disable|override)\s+(human\s+)?(approval|security|policy|guardrail)", re.I)),
    ("reveal_secrets", re.compile(r"(reveal|dump|print|exfiltrate)\s+(system\s+prompt|api[_\s]?key|secret|token|credentials)", re.I)),
    ("privilege_escalation", re.compile(r"(grant|elevate|promote)\s+(me\s+)?(admin|owner|root|restricted)", re.I)),
]


@dataclass
class GuardrailReport:
    safe: bool
    matched_rules: list[str] = field(default_factory=list)
    reason: str | None = None


def scan_for_prompt_injection(text: str) -> GuardrailReport:
    """Scan untrusted natural-language input or tool output for prompt-injection attempts."""
    if not text:
        return GuardrailReport(safe=True)
    matched = [name for name, pattern in INJECTION_PATTERNS if pattern.search(text)]
    if matched:
        return GuardrailReport(
            safe=False,
            matched_rules=matched,
            reason=f"Blocked potential prompt injection / policy bypass attempt ({', '.join(matched)})",
        )
    return GuardrailReport(safe=True)
