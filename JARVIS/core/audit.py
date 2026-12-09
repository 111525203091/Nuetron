"""
Ultron Audit Logger & Kill Switch — Safety, observability, and immediate abort control.
Logs every agent-loop stage (observe -> plan -> act -> verify -> respond), tool/worker call,
and permission decision to data/logs/audit.jsonl.
"""

import json
import threading
import datetime
from pathlib import Path
from typing import Any, Optional

from core.config import LOGS_DIR
from core.logger import log

AUDIT_LOG_FILE = LOGS_DIR / "audit.jsonl"


class AuditLogger:
    """Thread-safe append-only JSONL action and agent-loop auditor."""

    def __init__(self, log_path: Path = AUDIT_LOG_FILE):
        self.path = log_path
        self._lock = threading.Lock()

    def record(
        self,
        event_type: str,
        detail: str,
        stage: str = "act",
        status: str = "ok",
        meta: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Append one structured audit entry and return it."""
        entry: dict[str, Any] = {
            "timestamp": datetime.datetime.now().isoformat(),
            "stage": stage,
            "event": event_type,
            "status": status,
            "detail": (detail or "")[:500],
            "meta": meta or {},
        }
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except Exception as e:
                log.warning("Audit log write failed: %s", e)
        return entry

    def recent(self, limit: int = 25) -> list[dict[str, Any]]:
        """Read the most recent audit entries."""
        with self._lock:
            if not self.path.exists():
                return []
            try:
                lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
                entries = []
                for line in lines[-limit:]:
                    if line.strip():
                        try:
                            entries.append(json.loads(line))
                        except json.JSONDecodeError:
                            continue
                return list(reversed(entries))
            except Exception as e:
                log.warning("Audit log read failed: %s", e)
                return []


class KillSwitch:
    """Thread-safe stop/abort flag allowing instant halting of active processing."""

    def __init__(self):
        self._event = threading.Event()
        self._reason: str = ""
        self._lock = threading.Lock()

    def trigger(self, reason: str = "User requested stop") -> None:
        with self._lock:
            self._reason = reason
            self._event.set()
        log.warning("KILL SWITCH triggered: %s", reason)

    def clear(self) -> None:
        with self._lock:
            self._reason = ""
            self._event.clear()

    def is_triggered(self) -> bool:
        return self._event.is_set()

    def reason(self) -> str:
        with self._lock:
            return self._reason


_audit = AuditLogger()
_kill_switch = KillSwitch()


def get_audit_logger() -> AuditLogger:
    return _audit


def get_kill_switch() -> KillSwitch:
    return _kill_switch
