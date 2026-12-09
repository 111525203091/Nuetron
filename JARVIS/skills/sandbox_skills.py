"""
Ultron Sandbox & Notes Skills — Phase 3
  - Isolated Python code-execution sandbox (temp dir, -I isolated flag, stripped secrets, timeout)
  - Persistent local Markdown/text notes manager inside data/notes/
"""

import os
import re
import sys
import tempfile
import datetime
import subprocess
from pathlib import Path
from typing import Any

from core.config import NOTES_DIR
from core.logger import log

# Environment variables stripped inside the code-execution sandbox so scripts cannot leak API keys
_SENSITIVE_ENV_PREFIXES = (
    "GEMINI_", "NVIDIA_", "ANTHROPIC_", "XAI_", "OPENAI_", "GOOGLE_",
    "MICROSOFT_", "HOME_ASSISTANT_", "WEATHER_", "WOLFRAM_", "ULTRON_", "AWS_",
)


class SandboxSkills:
    """Safe isolated Python script runner and personal notes manager."""

    @staticmethod
    def run_python_sandbox(code: str, timeout: int = 10) -> dict[str, Any]:
        """
        Execute a Python snippet inside an isolated temporary directory with:
          - `python -I` (isolated mode: ignores user site-packages / PYTHONPATH injection)
          - Sanitized environment variables (strips all API keys & secrets)
          - Hard wall-clock timeout and output cap
        """
        clean_code = (code or "").strip()
        # Strip markdown fences if the user/LLM passed ```python ... ```
        m = re.match(r"^```(?:python|py)?\s*\n([\s\S]+?)\n```$", clean_code, re.IGNORECASE)
        if m:
            clean_code = m.group(1)

        if not clean_code:
            return {"ok": False, "stdout": "", "stderr": "No Python code provided.", "returncode": -1}

        safe_env = {
            k: v for k, v in os.environ.items()
            if not k.upper().startswith(_SENSITIVE_ENV_PREFIXES)
        }
        safe_env["PYTHONIOENCODING"] = "utf-8"

        try:
            with tempfile.TemporaryDirectory(prefix="ultron_sandbox_") as tmp_dir:
                script_path = Path(tmp_dir) / "snippet.py"
                script_path.write_text(clean_code, encoding="utf-8")

                proc = subprocess.run(
                    [sys.executable, "-I", str(script_path)],
                    cwd=tmp_dir,
                    env=safe_env,
                    capture_output=True,
                    text=True,
                    timeout=max(1, min(timeout, 20)),
                )
                return {
                    "ok": proc.returncode == 0,
                    "stdout": proc.stdout.strip()[:4000],
                    "stderr": proc.stderr.strip()[:2000],
                    "returncode": proc.returncode,
                }
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "stdout": "",
                "stderr": f"Sandbox execution timed out after {timeout}s.",
                "returncode": -1,
            }
        except Exception as e:
            return {"ok": False, "stdout": "", "stderr": f"Sandbox error: {e}", "returncode": -1}

    @classmethod
    def format_sandbox_result(cls, res: dict[str, Any]) -> str:
        lines = ["**Sandbox Result:**", "```"]
        if res.get("stdout"):
            lines.append(res["stdout"])
        if res.get("stderr"):
            lines.append(f"[stderr] {res['stderr']}")
        if not res.get("stdout") and not res.get("stderr"):
            lines.append("(no output)")
        lines.append(f"```\n*Exit code: {res.get('returncode')}*")
        return "\n".join(lines)

    # ─── Notes Management ────────────────────────────────────────────────────
    @staticmethod
    def _safe_note_path(title: str) -> Path:
        slug = re.sub(r"[^a-zA-Z0-9_\- ]+", "", (title or "").strip()).strip().replace(" ", "_")
        if not slug:
            slug = f"note_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
        return (NOTES_DIR / f"{slug[:60]}.md").resolve()

    @classmethod
    def save_note(cls, content: str, title: str = "") -> str:
        """Save a note locally into data/notes/."""
        body = (content or "").strip()
        if not body:
            return "Cannot save an empty note."
        if not title:
            # Derive short title from first few words
            words = re.findall(r"[a-zA-Z0-9]+", body)[:5]
            title = " ".join(words) or "quick_note"

        path = cls._safe_note_path(title)
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        entry = f"# {title}\n*Saved: {now}*\n\n{body}\n"
        path.write_text(entry, encoding="utf-8")
        return f"Saved your note to `{path.name}`."

    @staticmethod
    def list_notes() -> str:
        """List saved local notes."""
        NOTES_DIR.mkdir(parents=True, exist_ok=True)
        files = sorted(NOTES_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            return "You don't have any saved notes yet."
        lines = ["Your notes:"]
        for f in files[:20]:
            lines.append(f"• `{f.name}` ({f.stat().st_size} bytes)")
        return "\n".join(lines)

    @classmethod
    def read_note(cls, title: str) -> str:
        """Read a saved note by title or filename."""
        NOTES_DIR.mkdir(parents=True, exist_ok=True)
        target_clean = (title or "").strip().lower().replace(".md", "").replace(" ", "_")
        for f in NOTES_DIR.glob("*.md"):
            if f.stem.lower() == target_clean or target_clean in f.stem.lower():
                return f.read_text(encoding="utf-8", errors="replace")[:4000]
        return f"No note found matching '{title}'."
