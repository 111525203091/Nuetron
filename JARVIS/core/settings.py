"""
Ultron Settings & Integration Telemetry Manager — Phase 5
Stores user-editable voice, personality, and UI preferences in data/settings.json
and reports safe (secret-free) integration status for the HUD Dashboard.
"""

import json
import threading
import datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from core.config import (
    DATA_DIR,
    WAKE_WORD,
    GEMINI_API_KEY, GEMINI_MODEL,
    NVIDIA_API_KEY, NVIDIA_MODEL,
    XAI_API_KEY, XAI_MODEL,
    ANTHROPIC_API_KEY, ANTHROPIC_MODEL,
    GOOGLE_ACCESS_TOKEN, GOOGLE_REFRESH_TOKEN,
    MICROSOFT_ACCESS_TOKEN, MICROSOFT_REFRESH_TOKEN,
    HOME_ASSISTANT_URL, HOME_ASSISTANT_TOKEN,
)
from core.logger import log

SETTINGS_FILE = DATA_DIR / "settings.json"

PERSONA_STYLES = {
    "calm_witty": "Calm, dryly witty, sharp, and composed like a sharp peer.",
    "concise_exec": "Ultra-concise executive briefing style—direct answers, zero fluff.",
    "warm_mentor": "Warm, supportive, conversational, and encouraging while staying practical.",
    "technical_peer": "Precise senior-engineer peer style—crisp technical terminology and tradeoffs.",
}

CONCISENESS_MODES = {
    "concise": "Keep replies concise and easy to listen to unless deep detail is requested.",
    "balanced": "Use a balanced level of detail—brief summary first, helpful context second.",
    "detailed": "Provide thorough, structured explanations and step-by-step rationale when helpful.",
}

HUMOR_MODES = {
    "dry_wit": "Subtle dry wit where natural, never forced or theatrical.",
    "minimal": "Keep tone matter-of-fact and straightforward with minimal humor.",
    "playful": "Friendly, light conversational wit and warmth when appropriate.",
}


class SettingsManager:
    """Thread-safe persistent manager for Phase 5 personality, voice, and HUD settings."""

    def __init__(self, settings_path: Path = SETTINGS_FILE):
        self.path = Path(settings_path)
        self._lock = threading.Lock()
        self.data = self._load()

    def _defaults(self) -> dict[str, Any]:
        return {
            "personality": {
                "persona_style": "calm_witty",
                "conciseness": "concise",
                "humor_level": "dry_wit",
                "custom_directive": "",
            },
            "voice": {
                "voice_output_enabled": True,
                "wake_word_enabled": False,
                "wake_word": WAKE_WORD,
                "pitch": 0.72,
                "rate": 0.86,
            },
            "updated_at": "",
        }

    def _load(self) -> dict[str, Any]:
        cfg = self._defaults()
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    for section in ("personality", "voice"):
                        if isinstance(loaded.get(section), dict):
                            cfg[section].update(loaded[section])
                    if "updated_at" in loaded:
                        cfg["updated_at"] = loaded["updated_at"]
            except Exception as e:
                log.warning("Could not load settings.json: %s", e)
        return cfg

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.data["updated_at"] = datetime.datetime.now().isoformat()
            self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        except Exception as e:
            log.warning("Could not save settings.json: %s", e)

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "personality": dict(self.data["personality"]),
                "voice": dict(self.data["voice"]),
                "updated_at": self.data.get("updated_at", ""),
                "options": {
                    "persona_styles": list(PERSONA_STYLES.keys()),
                    "conciseness_modes": list(CONCISENESS_MODES.keys()),
                    "humor_levels": list(HUMOR_MODES.keys()),
                },
            }

    def update(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Validate and persist partial settings updates cleanly."""
        if not isinstance(updates, dict):
            return self.to_dict()

        with self._lock:
            p_in = updates.get("personality")
            if isinstance(p_in, dict):
                p = self.data["personality"]
                style = p_in.get("persona_style")
                if style in PERSONA_STYLES:
                    p["persona_style"] = style
                conc = p_in.get("conciseness")
                if conc in CONCISENESS_MODES:
                    p["conciseness"] = conc
                humor = p_in.get("humor_level")
                if humor in HUMOR_MODES:
                    p["humor_level"] = humor
                if "custom_directive" in p_in and isinstance(p_in["custom_directive"], str):
                    p["custom_directive"] = p_in["custom_directive"].strip()[:240]

            v_in = updates.get("voice")
            if isinstance(v_in, dict):
                v = self.data["voice"]
                if isinstance(v_in.get("voice_output_enabled"), bool):
                    v["voice_output_enabled"] = v_in["voice_output_enabled"]
                if isinstance(v_in.get("wake_word_enabled"), bool):
                    v["wake_word_enabled"] = v_in["wake_word_enabled"]
                if isinstance(v_in.get("wake_word"), str) and v_in["wake_word"].strip():
                    v["wake_word"] = v_in["wake_word"].strip().lower()[:32]
                if "pitch" in v_in:
                    try:
                        v["pitch"] = round(max(0.5, min(1.5, float(v_in["pitch"]))), 2)
                    except (TypeError, ValueError):
                        pass
                if "rate" in v_in:
                    try:
                        v["rate"] = round(max(0.5, min(1.5, float(v_in["rate"]))), 2)
                    except (TypeError, ValueError):
                        pass

            self._save()
        return self.to_dict()

    def build_personality_instructions(self) -> str:
        """Return compact persona tuning lines injected into the Brain system prompt."""
        with self._lock:
            p = dict(self.data["personality"])
        lines = [
            f"- Style preference: {PERSONA_STYLES.get(p['persona_style'], PERSONA_STYLES['calm_witty'])}",
            f"- Length preference: {CONCISENESS_MODES.get(p['conciseness'], CONCISENESS_MODES['concise'])}",
            f"- Humor preference: {HUMOR_MODES.get(p['humor_level'], HUMOR_MODES['dry_wit'])}",
        ]
        if p.get("custom_directive"):
            lines.append(f"- User preference note: {p['custom_directive']}")
        return "\n".join(lines)


def _is_key_set(val: str) -> bool:
    return bool(val and val.strip() and not val.strip().startswith("your_"))


def get_integrations_status() -> list[dict[str, Any]]:
    """Return secret-free integration health records for Dashboard & Settings UI."""
    ha_host = ""
    if _is_key_set(HOME_ASSISTANT_URL):
        try:
            parsed = urlparse(HOME_ASSISTANT_URL)
            ha_host = parsed.netloc or HOME_ASSISTANT_URL
        except Exception:
            ha_host = "configured"

    return [
        {
            "id": "gemini",
            "name": "Gemini Brain",
            "role": "Master Orchestrator",
            "configured": _is_key_set(GEMINI_API_KEY),
            "detail": GEMINI_MODEL if _is_key_set(GEMINI_API_KEY) else "Set GEMINI_API_KEY in .env",
        },
        {
            "id": "nemotron",
            "name": "NVIDIA Nemotron",
            "role": "Reasoning Worker",
            "configured": _is_key_set(NVIDIA_API_KEY),
            "detail": NVIDIA_MODEL if _is_key_set(NVIDIA_API_KEY) else "Set NVIDIA_API_KEY in .env",
        },
        {
            "id": "grok",
            "name": "xAI Grok",
            "role": "Optional Worker",
            "configured": _is_key_set(XAI_API_KEY),
            "detail": XAI_MODEL if _is_key_set(XAI_API_KEY) else "Set XAI_API_KEY in .env (optional)",
        },
        {
            "id": "claude",
            "name": "Anthropic Claude",
            "role": "Optional Worker",
            "configured": _is_key_set(ANTHROPIC_API_KEY),
            "detail": ANTHROPIC_MODEL if _is_key_set(ANTHROPIC_API_KEY) else "Set ANTHROPIC_API_KEY in .env (optional)",
        },
        {
            "id": "google_workspace",
            "name": "Google Workspace",
            "role": "Gmail & Calendar",
            "configured": _is_key_set(GOOGLE_ACCESS_TOKEN) or _is_key_set(GOOGLE_REFRESH_TOKEN),
            "detail": "OAuth connected" if (_is_key_set(GOOGLE_ACCESS_TOKEN) or _is_key_set(GOOGLE_REFRESH_TOKEN)) else "Set GOOGLE_ACCESS_TOKEN / GOOGLE_REFRESH_TOKEN in .env",
        },
        {
            "id": "microsoft_365",
            "name": "Microsoft 365",
            "role": "Outlook & Calendar",
            "configured": _is_key_set(MICROSOFT_ACCESS_TOKEN) or _is_key_set(MICROSOFT_REFRESH_TOKEN),
            "detail": "OAuth connected" if (_is_key_set(MICROSOFT_ACCESS_TOKEN) or _is_key_set(MICROSOFT_REFRESH_TOKEN)) else "Set MICROSOFT_ACCESS_TOKEN / MICROSOFT_REFRESH_TOKEN in .env",
        },
        {
            "id": "home_assistant",
            "name": "Home Assistant",
            "role": "Smart Home REST",
            "configured": _is_key_set(HOME_ASSISTANT_URL) and _is_key_set(HOME_ASSISTANT_TOKEN),
            "detail": f"Connected ({ha_host})" if (_is_key_set(HOME_ASSISTANT_URL) and _is_key_set(HOME_ASSISTANT_TOKEN)) else "Set HOME_ASSISTANT_URL & HOME_ASSISTANT_TOKEN in .env",
        },
    ]


_default_settings_manager: Optional[SettingsManager] = None


def get_settings_manager() -> SettingsManager:
    global _default_settings_manager
    if _default_settings_manager is None:
        _default_settings_manager = SettingsManager()
    return _default_settings_manager
