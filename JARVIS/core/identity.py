"""
Ultron Identity Manager — Derives and manages the active user's identity from Email.
"My name is whomever the user uses an E-mail."
"""

import json
import re
import threading
import datetime
from pathlib import Path
from typing import Optional

from core.config import DATA_DIR, OWNER_NAME, USER_EMAIL
from core.logger import log

PROFILE_FILE = DATA_DIR / "profile.json"


def extract_name_from_email(email: str) -> str:
    """
    Convert an email address into a natural first/display name.
    Examples:
        'saikrishna.rajan@gmail.com' -> 'Saikrishna'
        'alex_smith99@outlook.com'  -> 'Alex'
        'priya-k@company.io'        -> 'Priya'
    """
    if not email or "@" not in email:
        return ""
    local_part = email.strip().split("@", 1)[0]
    # Split on common email separators (dot, underscore, hyphen, plus)
    tokens = re.split(r"[._\-+]+", local_part)
    for tok in tokens:
        cleaned = re.sub(r"\d+$", "", tok).strip()
        if cleaned and any(c.isalpha() for c in cleaned):
            return cleaned.capitalize()
    fallback = re.sub(r"\d+$", "", local_part).strip()
    return fallback.capitalize() if fallback else ""


def is_valid_email(email: str) -> bool:
    """Basic syntactic email validation."""
    if not email or not isinstance(email, str):
        return False
    return bool(re.match(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$", email.strip()))


class UserProfile:
    """Thread-safe persistent profile storing active user email and resolved name."""

    def __init__(self, profile_path: Path = PROFILE_FILE):
        self.path = profile_path
        self._lock = threading.Lock()
        self.email: str = ""
        self.display_name: str = ""
        self._load()

    def _load(self):
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self.email = (data.get("email") or "").strip()
                self.display_name = (data.get("display_name") or "").strip()
            except Exception as e:
                log.warning("Could not read profile.json: %s", e)

        if not self.email and USER_EMAIL:
            self.email = USER_EMAIL.strip()
        if not self.display_name and self.email:
            self.display_name = extract_name_from_email(self.email)

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "email": self.email,
                "display_name": self.display_name,
                "updated_at": datetime.datetime.now().isoformat(),
            }
            self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception as e:
            log.warning("Could not save profile.json: %s", e)

    def set_email(self, email: str, display_name: Optional[str] = None) -> tuple[bool, str]:
        """Set active user email and derive/store their name."""
        email_clean = (email or "").strip()
        if not is_valid_email(email_clean):
            return False, "That doesn't look like a valid email address."

        derived = (display_name or "").strip() or extract_name_from_email(email_clean)
        with self._lock:
            self.email = email_clean
            self.display_name = derived or OWNER_NAME
            self._save()
        log.info("Active user updated via email: %s -> '%s'", self.email, self.display_name)
        return True, self.display_name

    def clear_email(self):
        """Reset back to default OWNER_NAME."""
        with self._lock:
            self.email = ""
            self.display_name = ""
            self._save()

    def get_name(self) -> str:
        """Return the resolved active user name (from email, or fallback OWNER_NAME)."""
        with self._lock:
            if self.display_name:
                return self.display_name
            if self.email:
                derived = extract_name_from_email(self.email)
                if derived:
                    return derived
            return OWNER_NAME

    def to_dict(self) -> dict:
        with self._lock:
            return {
                "email": self.email,
                "name": self.display_name or (extract_name_from_email(self.email) if self.email else OWNER_NAME),
                "has_email": bool(self.email),
            }


_profile_instance: Optional[UserProfile] = None
_profile_lock = threading.Lock()


def get_user_profile() -> UserProfile:
    """Return the process-wide UserProfile singleton."""
    global _profile_instance
    with _profile_lock:
        if _profile_instance is None:
            _profile_instance = UserProfile()
        return _profile_instance


def get_active_user_name() -> str:
    """Convenience helper returning whichever user name is active right now."""
    return get_user_profile().get_name()
