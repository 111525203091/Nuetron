"""
Ultron Typed Tool Registry — Phase 3
Provides schema-validated tool definitions, parameter checking, retries,
least-privilege confirmation gating, and automatic JSONL audit logging.
"""

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from core.audit import get_audit_logger
from core.logger import log


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any]
    requires_confirmation: bool = False
    retries: int = 1
    category: str = "general"


class ToolRegistry:
    """Central registry for all Ultron actions & tools with schemas, retries, and auditing."""

    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}
        self.audit = get_audit_logger()

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def get(self, name: str) -> Optional[ToolSpec]:
        return self._tools.get(name)

    def list_schemas(self) -> list[dict[str, Any]]:
        """Return JSON-serializable tool schemas for Brain/UI inspection."""
        return [
            {
                "name": t.name,
                "category": t.category,
                "description": t.description,
                "parameters": t.parameters,
                "requires_confirmation": t.requires_confirmation,
                "retries": t.retries,
            }
            for t in self._tools.values()
        ]

    def _validate_args(self, spec: ToolSpec, args: dict[str, Any]) -> Optional[str]:
        schema = spec.parameters or {}
        required = schema.get("required", [])
        props = schema.get("properties", {})

        for req_key in required:
            if req_key not in args or args[req_key] is None or args[req_key] == "":
                return f"Missing required parameter '{req_key}' for tool '{spec.name}'."

        type_map = {
            "string": str,
            "integer": int,
            "number": (int, float),
            "boolean": bool,
            "object": dict,
            "array": list,
        }
        for key, val in args.items():
            if key in props and val is not None:
                expected = props[key].get("type")
                py_type = type_map.get(expected)
                if py_type and not isinstance(val, py_type):
                    return f"Parameter '{key}' expected type '{expected}', got {type(val).__name__}."
        return None

    def execute(self, name: str, args: Optional[dict[str, Any]] = None, confirmed: bool = False) -> dict[str, Any]:
        """Validate arguments, enforce confirmation gate, retry on error, and log to audit."""
        spec = self._tools.get(name)
        if not spec:
            return {"ok": False, "tool": name, "error": f"Unknown tool '{name}'."}

        clean_args = dict(args or {})
        val_err = self._validate_args(spec, clean_args)
        if val_err:
            self.audit.record("tool_validation_error", f"{name}: {val_err}", stage="act", status="error")
            return {"ok": False, "tool": name, "error": val_err}

        if spec.requires_confirmation and not confirmed:
            self.audit.record("tool_confirmation_needed", f"{name}: {clean_args}", stage="act", status="pending")
            return {
                "ok": False,
                "tool": name,
                "requires_confirmation": True,
                "args": clean_args,
                "description": spec.description,
            }

        last_err = ""
        for attempt in range(spec.retries + 1):
            try:
                output = spec.handler(**clean_args)
                self.audit.record(
                    "tool_call",
                    f"{name} succeeded",
                    stage="act",
                    status="ok",
                    meta={"args": {k: str(v)[:120] for k, v in clean_args.items()}},
                )
                return {"ok": True, "tool": name, "result": output}
            except Exception as e:
                last_err = str(e)
                log.warning("Tool '%s' attempt %d failed: %s", name, attempt + 1, last_err)
                if attempt < spec.retries:
                    time.sleep(0.25)

        self.audit.record("tool_error", f"{name}: {last_err}", stage="act", status="error")
        return {"ok": False, "tool": name, "error": last_err}


def build_default_registry(brain=None, dispatcher=None) -> ToolRegistry:
    """Register all Phase 3 tools with typed schemas and confirmation rules."""
    from skills.system_skills import SystemSkills
    from skills.web_skills import WebSkills
    from skills.sandbox_skills import SandboxSkills
    from skills.home_skills import HomeAssistantSkills
    from skills.cloud_skills import CloudWorkspaceSkills

    reg = ToolRegistry()
    ha = HomeAssistantSkills()
    cloud = CloudWorkspaceSkills()

    reg.register(ToolSpec(
        name="web_search",
        category="web",
        description="Search the web and optionally summarize results safely as untrusted data.",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string"}, "summarize": {"type": "boolean"}},
            "required": ["query"],
        },
        handler=lambda query, summarize=True: WebSkills.search_and_summarize(query, brain=brain if summarize else None),
        requires_confirmation=False,
        retries=1,
    ))

    reg.register(ToolSpec(
        name="calendar_list",
        category="calendar",
        description="List upcoming events from Google Calendar and Microsoft Outlook Calendar.",
        parameters={
            "type": "object",
            "properties": {"provider": {"type": "string"}, "days": {"type": "integer"}},
            "required": [],
        },
        handler=lambda provider="all", days=3: cloud.format_upcoming_events(provider=provider, days=days),
        requires_confirmation=False,
        retries=1,
    ))

    reg.register(ToolSpec(
        name="email_list_unread",
        category="email",
        description="Read unread emails from Gmail and Outlook safely marked as untrusted data.",
        parameters={
            "type": "object",
            "properties": {"provider": {"type": "string"}, "limit": {"type": "integer"}},
            "required": [],
        },
        handler=lambda provider="all", limit=5: cloud.format_unread_emails(provider=provider, limit=limit),
        requires_confirmation=False,
        retries=1,
    ))

    reg.register(ToolSpec(
        name="email_send",
        category="email",
        description="Send an email via Gmail or Microsoft Outlook (always requires user confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "provider": {"type": "string"},
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["to", "subject", "body"],
        },
        handler=lambda to, subject, body, provider="google": cloud.send_email(provider=provider, to_addr=to, subject=subject, body=body),
        requires_confirmation=True,
        retries=0,
    ))

    reg.register(ToolSpec(
        name="file_find",
        category="files",
        description="Find files inside user-approved folders.",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string"}, "directory": {"type": "string"}},
            "required": ["query"],
        },
        handler=lambda query, directory=".": SystemSkills.search_files(query, directory=directory),
        requires_confirmation=False,
    ))

    reg.register(ToolSpec(
        name="file_organize",
        category="files",
        description="Organize files in an approved folder by file type (requires confirmation).",
        parameters={
            "type": "object",
            "properties": {"directory": {"type": "string"}},
            "required": ["directory"],
        },
        handler=lambda directory: SystemSkills.organize_files(directory, dry_run=False),
        requires_confirmation=True,
        retries=0,
    ))

    reg.register(ToolSpec(
        name="note_save",
        category="notes",
        description="Save a local Markdown note.",
        parameters={
            "type": "object",
            "properties": {"content": {"type": "string"}, "title": {"type": "string"}},
            "required": ["content"],
        },
        handler=lambda content, title="": SandboxSkills.save_note(content=content, title=title),
        requires_confirmation=False,
    ))

    reg.register(ToolSpec(
        name="python_sandbox",
        category="code",
        description="Run a Python code snippet safely inside an isolated sandbox.",
        parameters={
            "type": "object",
            "properties": {"code": {"type": "string"}, "timeout": {"type": "integer"}},
            "required": ["code"],
        },
        handler=lambda code, timeout=10: SandboxSkills.format_sandbox_result(
            SandboxSkills.run_python_sandbox(code=code, timeout=timeout)
        ),
        requires_confirmation=False,
        retries=0,
    ))

    reg.register(ToolSpec(
        name="home_devices",
        category="smart_home",
        description="List Home Assistant devices and their states.",
        parameters={
            "type": "object",
            "properties": {"domain": {"type": "string"}},
            "required": [],
        },
        handler=lambda domain="": ha.list_devices(domain=domain),
        requires_confirmation=False,
        retries=1,
    ))

    reg.register(ToolSpec(
        name="home_call_service",
        category="smart_home",
        description="Control a Home Assistant entity (turn_on, turn_off, etc.).",
        parameters={
            "type": "object",
            "properties": {
                "domain": {"type": "string"},
                "service": {"type": "string"},
                "entity_id": {"type": "string"},
            },
            "required": ["domain", "service", "entity_id"],
        },
        handler=lambda domain, service, entity_id: ha.call_service(domain=domain, service=service, entity_id=entity_id),
        requires_confirmation=False,
        retries=1,
    ))

    return reg
