"""
Ultron Proactive Behavior Engine — Phase 4
  - Morning Briefing: Weather + Google/Microsoft Calendar + Priority Unread Emails
    + Pending Tasks + Topic News (fenced as UNTRUSTED_DATA).
  - Routine & Context Alerts: Matches stored SQLite habits/projects + pending tasks
    against time of day with per-day deduplication (never nagging).
  - Subtle Next-Step Suggestions: Suggests useful next actions with cooldown &
    question-suppression so Ultron stays helpful without being annoying.
"""

import json
import re
import time
import datetime
import threading
from pathlib import Path
from typing import Any, Callable, Optional

from core.config import DATA_DIR
from core.identity import get_active_user_name
from core.audit import get_audit_logger
from core.logger import log

PROACTIVE_FILE = DATA_DIR / "proactive.json"


class ProactiveEngine:
    """Proactive briefing, routine alerts, and subtle next-step suggestions."""

    def __init__(
        self,
        brain=None,
        web=None,
        cloud=None,
        tasks=None,
        config_path: Path = PROACTIVE_FILE,
        on_alert: Optional[Callable[[dict[str, Any]], None]] = None,
    ):
        self.brain = brain
        self.web = web
        self.cloud = cloud
        self.tasks = tasks
        self.config_path = Path(config_path)
        self.on_alert = on_alert
        self.audit = get_audit_logger()
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._scheduler_thread: Optional[threading.Thread] = None

        # Runtime anti-annoyance state
        self._last_suggestion_turn = -10
        self._turn_counter = 0

        self.settings = self._load_settings()

    def _default_settings(self) -> dict[str, Any]:
        return {
            "proactive_enabled": True,
            "suggestions_enabled": True,
            "suggestion_cooldown_turns": 3,
            "briefing_hour": 8,
            "briefing_topics": ["technology", "AI"],
            "last_briefing_date": "",
            "fired_alerts_today": {},  # {"date": "YYYY-MM-DD", "keys": [...]}
        }

    def _load_settings(self) -> dict[str, Any]:
        cfg = self._default_settings()
        if self.config_path.exists():
            try:
                loaded = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cfg.update(loaded)
            except Exception as e:
                log.warning("Could not load proactive.json: %s", e)
        return cfg

    def _save_settings(self) -> None:
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
        except Exception as e:
            log.warning("Could not save proactive.json: %s", e)

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Update proactive preferences safely."""
        with self._lock:
            for k in ("proactive_enabled", "suggestions_enabled", "suggestion_cooldown_turns", "briefing_hour", "briefing_topics"):
                if k in updates and updates[k] is not None:
                    self.settings[k] = updates[k]
            self._save_settings()
            return dict(self.settings)

    def set_topics(self, topics: list[str]) -> list[str]:
        """Set news topics for morning briefings."""
        cleaned = [t.strip() for t in topics if t and t.strip()][:6]
        if not cleaned:
            cleaned = ["technology", "AI"]
        with self._lock:
            self.settings["briefing_topics"] = cleaned
            self._save_settings()
        self.audit.record("proactive_topics_updated", ", ".join(cleaned), stage="observe")
        return cleaned

    def get_topics(self) -> list[str]:
        """Combine user-configured topics with project/preference hints from long-term memory."""
        with self._lock:
            topics = list(self.settings.get("briefing_topics", ["technology"]))

        if self.brain and hasattr(self.brain, "memory_store"):
            try:
                projects = self.brain.memory_store.long_term.list_memories(category="project", limit=3)
                for p in projects:
                    # Extract short topical noun phrase if compact
                    words = re.findall(r"[A-Za-z0-9+#.-]{3,20}", p.get("content", ""))
                    if words and len(topics) < 4:
                        candidate = words[-1]
                        if candidate.lower() not in {t.lower() for t in topics} and candidate.lower() not in {"project", "building", "working"}:
                            topics.append(candidate)
            except Exception:
                pass
        return topics[:4]

    # ─── Morning Briefing ────────────────────────────────────────────────────
    def build_morning_briefing(self, use_llm: bool = True) -> str:
        """
        Assemble Morning Briefing across weather, Google/Microsoft calendar,
        important unread emails, pending tasks/reminders, and topic news.
        """
        user_name = get_active_user_name()
        now = datetime.datetime.now()
        sections: list[str] = []

        # 1. Weather
        weather_text = "Weather unavailable."
        if self.web:
            try:
                weather_text = self.web.get_local_weather()
                if "Could not" in weather_text:
                    weather_text = self.web.get_weather("London")
            except Exception as e:
                weather_text = f"Weather check skipped ({e})"
        sections.append(f"### Weather\n{weather_text}")

        # 2. Calendar (Google + Microsoft)
        cal_text = "No calendar provider configured."
        if self.cloud:
            try:
                cal_text = self.cloud.format_upcoming_events(provider="all", days=1)
            except Exception as e:
                cal_text = f"Calendar check failed: {e}"
        sections.append(f"### Today's Schedule\n{cal_text}")

        # 3. Important Unread Emails (strictly UNTRUSTED_DATA)
        mail_text = "Inbox clear or not connected."
        if self.cloud:
            try:
                status = self.cloud.provider_status()
                if status.get("google") or status.get("microsoft"):
                    emails = self.cloud.list_unread_emails(provider="all", limit=5)
                    if emails:
                        # Highlight urgent/important keywords
                        urgent_words = {"urgent", "asap", "deadline", "interview", "invoice", "action required", "important"}
                        prioritized = sorted(
                            emails,
                            key=lambda m: any(w in (m.get("subject", "") + " " + m.get("snippet", "")).lower() for w in urgent_words),
                            reverse=True,
                        )
                        mail_lines = [
                            f"• [{m['provider']}] From `{m['from']}` — **{m['subject']}** | [UNTRUSTED_DATA]: {m['snippet'][:120]}"
                            for m in prioritized[:4]
                        ]
                        mail_text = "\n".join(mail_lines)
                    else:
                        mail_text = "No unread messages right now."
                else:
                    mail_text = "Gmail / Outlook tokens not configured in `.env`."
            except Exception as e:
                mail_text = f"Email check failed: {e}"
        sections.append(f"### Priority Inbox\n{mail_text}")

        # 4. Pending Tasks & Reminders
        tasks_text = "All caught up—no pending tasks."
        if self.tasks:
            try:
                tasks_text = self.tasks.list_tasks(show_done=False)
            except Exception:
                pass
        sections.append(f"### Tasks & Reminders\n{tasks_text}")

        # 5. News on User Topics
        topics = self.get_topics()
        news_chunks: list[str] = []
        if self.web:
            for topic in topics[:2]:
                try:
                    n = self.web.get_news(topic, count=2)
                    if n and "Could not fetch news" not in n:
                        news_chunks.append(n)
                except Exception:
                    continue
        news_text = "\n\n".join(news_chunks) if news_chunks else "News feed unreachable offline."
        sections.append(f"### Headlines ({', '.join(topics[:2])})\n{news_text}")

        raw_briefing = "\n\n".join(sections)

        with self._lock:
            self.settings["last_briefing_date"] = now.strftime("%Y-%m-%d")
            self._save_settings()

        self.audit.record("proactive_briefing", f"Generated briefing ({len(topics)} topics)", stage="act")

        if use_llm and self.brain:
            synthesized = self.brain.think(
                f"Deliver a crisp, calm, natural morning briefing for {user_name} ({now.strftime('%A, %B %d')}) "
                "summarizing the key items below and ending with one helpful suggestion for what to tackle first.",
                context=raw_briefing,
            )
            if synthesized and "connection hiccup" not in synthesized.lower():
                return synthesized

        return f"Good {'morning' if now.hour < 12 else 'day'}, {user_name}. Here's your briefing for **{now.strftime('%A, %B %d')}**:\n\n{raw_briefing}"

    # ─── Routine & Context Alerts ────────────────────────────────────────────
    def _time_bucket(self, hour: int) -> str:
        if 5 <= hour < 12:
            return "morning"
        if 12 <= hour < 17:
            return "afternoon"
        if 17 <= hour < 22:
            return "evening"
        return "night"

    def _already_fired_today(self, alert_key: str, today_str: str) -> bool:
        fired = self.settings.get("fired_alerts_today", {})
        if fired.get("date") != today_str:
            return False
        return alert_key in fired.get("keys", [])

    def _mark_fired_today(self, alert_key: str, today_str: str) -> None:
        with self._lock:
            fired = self.settings.get("fired_alerts_today", {})
            if fired.get("date") != today_str:
                fired = {"date": today_str, "keys": []}
            if alert_key not in fired["keys"]:
                fired["keys"].append(alert_key)
            self.settings["fired_alerts_today"] = fired
            self._save_settings()

    def check_routine_alerts(self, now: Optional[datetime.datetime] = None, mark_fired: bool = True) -> list[dict[str, str]]:
        """
        Inspect SQLite habit/project memories and pending tasks to generate
        non-duplicate, context-aware alerts for the current time window.
        """
        if not self.settings.get("proactive_enabled", True):
            return []

        now = now or datetime.datetime.now()
        today_str = now.strftime("%Y-%m-%d")
        bucket = self._time_bucket(now.hour)
        user_name = get_active_user_name()
        alerts: list[dict[str, str]] = []

        # 1. Check habit memories matching current time-of-day bucket
        if self.brain and hasattr(self.brain, "memory_store"):
            try:
                habits = self.brain.memory_store.long_term.list_memories(category="habit", limit=15)
                for h in habits:
                    content = h.get("content", "")
                    low = content.lower()
                    matched_bucket = (
                        (bucket == "morning" and any(w in low for w in ("morning", "6am", "7am", "8am", "9am", "wake")))
                        or (bucket == "afternoon" and any(w in low for w in ("afternoon", "lunch", "noon", "midday")))
                        or (bucket == "evening" and any(w in low for w in ("evening", "night", "5pm", "6pm", "7pm", "8pm", "wind down")))
                    )
                    if matched_bucket:
                        key = f"habit:{h['id']}:{bucket}"
                        if not self._already_fired_today(key, today_str):
                            alerts.append({
                                "key": key,
                                "type": "routine",
                                "message": f"Hey {user_name}, friendly {bucket} nudge based on your routine: {content}",
                            })
                            if mark_fired:
                                self._mark_fired_today(key, today_str)
            except Exception as e:
                log.warning("Routine check error: %s", e)

        # 2. Pending high-priority tasks summary once per morning/afternoon
        if self.tasks:
            pending = [t for t in self.tasks.tasks if not t.get("done") and t.get("type") == "task"]
            if pending:
                key = f"tasks:{bucket}"
                if not self._already_fired_today(key, today_str):
                    titles = ", ".join(t["title"] for t in pending[:3])
                    extra = f" (+{len(pending) - 3} more)" if len(pending) > 3 else ""
                    alerts.append({
                        "key": key,
                        "type": "tasks",
                        "message": f"You've got {len(pending)} open task(s) on your plate this {bucket}: {titles}{extra}.",
                    })
                    if mark_fired:
                        self._mark_fired_today(key, today_str)

        if alerts:
            self.audit.record("proactive_alerts", f"Generated {len(alerts)} alert(s) for {bucket}", stage="act")
        return alerts

    # ─── Non-Annoying Next-Step Suggestions ──────────────────────────────────
    def suggest_next_step(self, action: str, reply_text: str) -> str:
        """
        Offer at most one concise, context-appropriate next step—never nagging.
        Respects cooldown turns and suppresses if reply already asks a question.
        """
        self._turn_counter += 1
        if not self.settings.get("proactive_enabled", True) or not self.settings.get("suggestions_enabled", True):
            return ""

        cooldown = int(self.settings.get("suggestion_cooldown_turns", 3))
        if (self._turn_counter - self._last_suggestion_turn) < cooldown:
            return ""

        # Do not stack another question if the assistant already ended with one or showed a permission card
        stripped = (reply_text or "").strip()
        if not stripped or stripped.endswith("?") or "permission-card" in stripped:
            return ""

        suggestion_map = {
            "email_list": "Want me to pull up your calendar to check for any scheduling conflicts, or draft a quick reply?",
            "calendar_list": "Want me to set a reminder 15 minutes before your next meeting?",
            "run_python_sandbox": "Need me to save the output as a note or tweak the script?",
            "get_weather": "Want me to run your full morning briefing with calendar and top news too?",
            "get_local_weather": "Want me to run your full morning briefing with calendar and top news too?",
            "summarize_file": "Would you like me to save the key takeaways into your notes?",
            "add_task": "Want me to set a timed reminder for that so it doesn't slip?",
        }

        tip = suggestion_map.get(action, "")
        if not tip:
            return ""

        self._last_suggestion_turn = self._turn_counter
        self.audit.record("proactive_suggestion", f"{action}: {tip}", stage="respond")
        return f"\n\n💡 *Next step:* {tip}"

    # ─── Background Scheduler ────────────────────────────────────────────────
    def start_scheduler(self, poll_seconds: int = 300) -> None:
        """Start daemon loop checking routine alerts and morning briefing time."""
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            return
        self._stop_event.clear()

        def _loop():
            while not self._stop_event.wait(timeout=poll_seconds):
                try:
                    if not self.settings.get("proactive_enabled", True):
                        continue
                    now = datetime.datetime.now()
                    today = now.strftime("%Y-%m-%d")
                    brief_hr = int(self.settings.get("briefing_hour", 8))
                    if now.hour == brief_hr and self.settings.get("last_briefing_date") != today:
                        briefing = self.build_morning_briefing(use_llm=True)
                        if self.on_alert:
                            self.on_alert({"type": "briefing", "message": briefing})

                    for alert in self.check_routine_alerts(now=now, mark_fired=True):
                        if self.on_alert:
                            self.on_alert(alert)
                except Exception as e:
                    log.warning("Proactive scheduler tick error: %s", e)

        self._scheduler_thread = threading.Thread(target=_loop, daemon=True, name="ultron-proactive")
        self._scheduler_thread.start()
        log.info("Proactive scheduler started.")

    def stop_scheduler(self) -> None:
        self._stop_event.set()
