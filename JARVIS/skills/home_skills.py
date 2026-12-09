"""
Ultron Smart Home Skills — Home Assistant REST API Integration (Phase 3)
Uses standard requests REST calls against HOME_ASSISTANT_URL with long-lived Bearer token.
"""

import time
import requests
from typing import Any, Optional

from core.config import HOME_ASSISTANT_URL, HOME_ASSISTANT_TOKEN
from core.logger import log


class HomeAssistantSkills:
    """Interact with Home Assistant entities and services safely via REST."""

    # Domains that alter physical security or high-power appliances -> require confirmation
    SENSITIVE_DOMAINS = {"lock", "alarm_control_panel", "garage_door", "cover", "climate", "water_heater"}

    def __init__(
        self,
        base_url: Optional[str] = None,
        token: Optional[str] = None,
    ):
        self.base_url = (base_url if base_url is not None else HOME_ASSISTANT_URL).rstrip("/")
        self.token = token if token is not None else HOME_ASSISTANT_TOKEN
        self.session = requests.Session()

    def is_configured(self) -> bool:
        return bool(self.base_url and self.token)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    def _request_with_retry(self, method: str, path: str, json_body: Optional[dict] = None, retries: int = 2) -> tuple[bool, Any]:
        if not self.is_configured():
            return False, (
                "Home Assistant isn't configured yet. Add `HOME_ASSISTANT_URL` (e.g. `http://homeassistant.local:8123`) "
                "and a Long-Lived Access Token as `HOME_ASSISTANT_TOKEN` in `.env`."
            )

        url = f"{self.base_url}/api/{path.lstrip('/')}"
        last_err = ""
        for attempt in range(retries + 1):
            try:
                resp = self.session.request(
                    method=method.upper(),
                    url=url,
                    headers=self._headers(),
                    json=json_body,
                    timeout=8,
                )
                if 200 <= resp.status_code < 300:
                    return True, resp.json() if resp.text else {}
                if resp.status_code in (401, 403):
                    return False, "Home Assistant rejected the access token (HTTP 401/403)."
                last_err = f"HTTP {resp.status_code}: {resp.text[:160]}"
            except Exception as e:
                last_err = str(e)
            if attempt < retries:
                time.sleep(0.4)
        return False, f"Home Assistant request failed: {last_err}"

    def list_devices(self, domain: Optional[str] = None, limit: int = 25) -> str:
        """List smart home entities optionally filtered by domain (light, switch, climate, sensor)."""
        ok, data = self._request_with_retry("GET", "states")
        if not ok:
            return str(data)

        if not isinstance(data, list):
            return "No entities returned by Home Assistant."

        dom_filter = (domain or "").strip().lower()
        filtered = []
        for item in data:
            eid = item.get("entity_id", "")
            if dom_filter and not eid.startswith(f"{dom_filter}."):
                continue
            attrs = item.get("attributes") or {}
            friendly = attrs.get("friendly_name", eid)
            state = item.get("state", "unknown")
            filtered.append(f"• **{friendly}** (`{eid}`): `{state}`")
            if len(filtered) >= limit:
                break

        if not filtered:
            return f"No Home Assistant devices found" + (f" in domain `{dom_filter}`." if dom_filter else ".")
        return "Smart home status:\n\n" + "\n".join(filtered)

    def get_state(self, entity_id: str) -> str:
        """Fetch current state of one entity."""
        ok, data = self._request_with_retry("GET", f"states/{entity_id.strip()}")
        if not ok:
            return str(data)
        attrs = data.get("attributes") or {}
        name = attrs.get("friendly_name", entity_id)
        return f"**{name}** (`{entity_id}`) is currently `{data.get('state', 'unknown')}`."

    def resolve_entity_id(self, name_or_id: str, preferred_domain: Optional[str] = None) -> Optional[str]:
        """Resolve a friendly name like 'living room light' to a Home Assistant entity_id."""
        cleaned = (name_or_id or "").strip().lower()
        if "." in cleaned and " " not in cleaned:
            return cleaned

        if not self.is_configured():
            return None

        ok, data = self._request_with_retry("GET", "states", retries=1)
        if not ok or not isinstance(data, list):
            return None

        for item in data:
            eid = (item.get("entity_id") or "").lower()
            if preferred_domain and not eid.startswith(f"{preferred_domain}."):
                continue
            friendly = ((item.get("attributes") or {}).get("friendly_name") or "").lower()
            if cleaned == friendly or cleaned in friendly or cleaned.replace(" ", "_") in eid:
                return eid
        return None

    def call_service(
        self,
        domain: str,
        service: str,
        entity_id: str,
        extra_data: Optional[dict[str, Any]] = None,
    ) -> str:
        """Invoke a Home Assistant service (e.g. light/turn_on)."""
        payload: dict[str, Any] = {"entity_id": entity_id}
        if extra_data:
            payload.update(extra_data)

        ok, data = self._request_with_retry("POST", f"services/{domain}/{service}", json_body=payload)
        if not ok:
            return str(data)
        return f"Done—triggered `{domain}.{service}` on `{entity_id}`."
