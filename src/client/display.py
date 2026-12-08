"""Human-readable formatting of Agent results for the CLI/demo client.

Deliberately generic: it only walks the well-known payload groups from
api-contract.md section 5 (``availability``, ``substitution``,
``procurement_plan``, ``reservation``) plus ``error``. It does not assume
real business data is present yet -- while TV2/TV4 handlers are not wired,
the payload is the ``MOCK`` shape from src/common/handler.py, which this
code also prints without error.
"""
from __future__ import annotations

import json

from .api_client import AgentError, AgentResult

_SECTION_ORDER = ("availability", "substitution", "procurement_plan", "reservation")


def _indent(text: str, prefix: str = "    ") -> str:
    return "\n".join(prefix + line for line in text.splitlines())


def format_result(result: AgentResult) -> str:
    lines = [f"status: {result.status} (http: {result.http_status})"]
    if result.envelope is not None:
        lines.append(
            f"trace_id: {result.envelope.trace_id}  "
            f"message_id: {result.envelope.message_id}  "
            f"reply_to: {result.envelope.reply_to}"
        )

    payload = dict(result.payload)
    for key in _SECTION_ORDER:
        if key in payload:
            value = payload.pop(key)
            lines.append(f"{key}:")
            lines.append(_indent(json.dumps(value, indent=2, ensure_ascii=False)))

    if payload:
        lines.append("other:")
        lines.append(_indent(json.dumps(payload, indent=2, ensure_ascii=False)))

    return "\n".join(lines)


def format_error(error: AgentError) -> str:
    layer_info: list[str] = []
    if error.http_status is not None:
        layer_info.append(f"http={error.http_status}")
    if error.envelope_status is not None:
        layer_info.append(f"envelope={error.envelope_status}")
    suffix = f" ({', '.join(layer_info)})" if layer_info else ""

    lines = [f"ERROR [{error.error_code}]{suffix}: {error.message}"]
    if error.details:
        lines.append("details:")
        lines.append(_indent(json.dumps(error.details, indent=2, ensure_ascii=False)))
    remainder = {k: v for k, v in error.payload.items() if k != "error"}
    if remainder:
        lines.append("partial business data kept despite the error:")
        lines.append(_indent(json.dumps(remainder, indent=2, ensure_ascii=False)))
    return "\n".join(lines)