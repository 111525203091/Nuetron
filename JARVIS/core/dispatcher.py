"""
JARVIS Dispatcher — Routes intents to skills and returns responses
"""

import random
import datetime
from typing import Optional, Callable

from core.identity import get_active_user_name, get_user_profile
from core.audit import get_audit_logger
from core.brain import JarvisBrain
from core.intent_parser import Intent
from core.tools import build_default_registry
from core.proactive import ProactiveEngine
from core.logger import log
from skills.system_skills import SystemSkills
from skills.web_skills import WebSkills
from skills.task_skills import TaskSkills
from skills.cloud_skills import CloudWorkspaceSkills
from skills.home_skills import HomeAssistantSkills
from skills.sandbox_skills import SandboxSkills


class Dispatcher:
    """Routes parsed intents to the appropriate JARVIS skill."""

    def __init__(self, brain: JarvisBrain, on_reminder: Optional[Callable] = None, voice=None):
        self.brain = brain
        self.voice = voice
        self.sys = SystemSkills()
        self.web = WebSkills()
        self.tasks = TaskSkills(on_reminder=on_reminder)
        self.cloud = CloudWorkspaceSkills()
        self.home = HomeAssistantSkills()
        self.sandbox = SandboxSkills()
        self.registry = build_default_registry(brain=brain, dispatcher=self)
        self.proactive = ProactiveEngine(brain=brain, web=self.web, cloud=self.cloud, tasks=self.tasks)
        self.audit = get_audit_logger()
        log.info("Dispatcher initialized.")

    def _gate_folder_access(self, result: str, user_name: str, retry_cb: Optional[Callable] = None) -> Optional[str]:
        """If a file operation returned NEEDS_FOLDER_PERMISSION::folder, ask user via confirmation card."""
        if not isinstance(result, str) or not result.startswith("NEEDS_FOLDER_PERMISSION::"):
            return None
        folder = result.split("::", 1)[1].strip()
        self.brain.pending_permission = {
            "subagent": "files",
            "action": f"Allow local file access to folder `{folder}`",
            "command": "",
            "internal_action": "grant_folder",
            "payload": {"folder": folder, "callback": retry_cb},
            "timestamp": datetime.datetime.now().isoformat(),
        }
        card = self.brain._format_permission_card("files", f"Allow access to `{folder}`", "")
        return (
            f"`{folder}` isn't in your approved folders yet, {user_name}. "
            f"Want to grant access so I can check it?\n{card}"
        )

    def dispatch(self, intent: Intent, files: Optional[list] = None) -> str:
        """
        Route an intent to the appropriate handler, optionally adding one subtle
        next-step suggestion without being annoying.
        """
        reply = self._dispatch_inner(intent, files=files)
        if intent.action not in ("stop", "exit", "reset_conversation", "morning_briefing"):
            tip = self.proactive.suggest_next_step(intent.action, reply)
            if tip:
                reply = f"{reply}{tip}"
        return reply

    def _dispatch_inner(self, intent: Intent, files: Optional[list] = None) -> str:
        """Core intent router."""
        action = intent.action
        target = intent.target
        params = intent.params
        user_name = get_active_user_name()

        log.info("Dispatching action: %s | target: %s", action, target)
        self.audit.record("dispatch", f"{action}: {target[:100]}", stage="act")

        # ─── Kill Switch / Stop ───────────────────────────────────────────────
        if action == "stop":
            if self.voice:
                self.voice.stop_speaking()
            return self.brain.trigger_stop("Stop command received")

        # ─── User Email Profile ───────────────────────────────────────────────
        elif action == "set_email":
            ok, res = get_user_profile().set_email(target)
            if ok:
                return f"Got it, {res}! I've updated your profile to `{target}` and I'll address you as **{res}**."
            return res

        # ─── Time / Date ──────────────────────────────────────────────────────
        elif action == "get_time":
            import datetime as _dt
            now = _dt.datetime.now()
            return f"It's **{now.strftime('%I:%M %p')}** right now, {user_name}."

        elif action == "get_date":
            import datetime as _dt
            now = _dt.datetime.now()
            return f"Today is **{now.strftime('%A, %B %d, %Y')}**, {user_name}."

        # ─── System Info ──────────────────────────────────────────────────────
        elif action == "get_system_info":
            info = self.sys.get_system_info()
            return f"Here's how your system is looking right now, {user_name}:\n\n{info}"

        elif action == "get_uptime":
            info = self.sys.get_uptime()
            return f"Your PC has been up for {info}, {user_name}."

        elif action == "get_processes":
            info = self.sys.get_running_processes()
            return f"Here are the most active apps running right now, {user_name}:\n\n{info}"

        elif action == "get_network_info":
            info = self.sys.get_network_info()
            return f"Here's your current network status, {user_name}:\n\n{info}"

        # ─── Web / Info ───────────────────────────────────────────────────────
        elif action == "get_public_ip":
            info = self.web.get_public_ip()
            return f"Your public IP address is {info}, {user_name}."

        elif action == "check_internet":
            info = self.web.check_internet()
            return f"Your connection looks solid, {user_name}: {info}"

        elif action == "summarize_search":
            query = target or intent.raw
            return self.web.search_and_summarize(query, brain=self.brain)

        elif action == "search_web":
            query = target or intent.raw
            info = self.web.search_web(query, open_browser=False)
            return f"Here's what I found for **{query}**, {user_name}:\n\n{info}"

        # ─── Cloud Calendar & Email (Google + Microsoft) ──────────────────────
        elif action == "calendar_list":
            provider = (target or "all").lower()
            return self.cloud.format_upcoming_events(provider=provider, days=3)

        elif action == "email_list":
            provider = (target or "all").lower()
            return self.cloud.format_unread_emails(provider=provider, limit=5)

        elif action == "email_send":
            provider = params.get("provider") or "google"
            to_addr = params.get("to", "")
            subject = params.get("subject", "")
            body = params.get("body", "")
            self.brain.pending_permission = {
                "subagent": "email",
                "action": f"Send email via {provider.capitalize()} to `{to_addr}` — Subject: \"{subject}\"",
                "command": "",
                "internal_action": "send_email",
                "payload": {"provider": provider, "to": to_addr, "subject": subject, "body": body},
                "timestamp": datetime.datetime.now().isoformat(),
            }
            card = self.brain._format_permission_card("email", f"Send email to {to_addr}: {subject}", "")
            return (
                f"I drafted that email to `{to_addr}` with subject **{subject}**, {user_name}. "
                f"Should I go ahead and send it?\n{card}"
            )

        # ─── Smart Home (Home Assistant) ──────────────────────────────────────
        elif action == "home_devices":
            return self.home.list_devices()

        elif action == "home_control":
            desired = params.get("state", "on")
            service = "turn_on" if desired == "on" else "turn_off"
            if not self.home.is_configured():
                return self.home.list_devices()
            entity_id = self.home.resolve_entity_id(target)
            if not entity_id:
                return f"I couldn't find a Home Assistant device matching '{target}', {user_name}."
            domain = entity_id.split(".", 1)[0]
            if domain in self.home.SENSITIVE_DOMAINS:
                self.brain.pending_permission = {
                    "subagent": "home",
                    "action": f"Trigger `{domain}.{service}` on `{entity_id}`",
                    "command": "",
                    "internal_action": "home_service",
                    "payload": {"domain": domain, "service": service, "entity_id": entity_id},
                    "timestamp": datetime.datetime.now().isoformat(),
                }
                card = self.brain._format_permission_card("home", f"{service} {entity_id}", "")
                return f"Confirming before touching **{entity_id}**, {user_name}:\n{card}"
            return self.home.call_service(domain=domain, service=service, entity_id=entity_id)

        # ─── Notes & Code Sandbox ─────────────────────────────────────────────
        elif action == "save_note":
            return self.sandbox.save_note(target)

        elif action == "list_notes":
            return self.sandbox.list_notes()

        elif action == "read_note":
            return self.sandbox.read_note(target)

        elif action == "run_python_sandbox":
            res = self.sandbox.run_python_sandbox(target)
            return self.sandbox.format_sandbox_result(res)

        elif action == "open_url":
            url = target or intent.raw
            result = self.web.open_url(url)
            return f"Opening that link for you now, {user_name}."

        elif action == "wikipedia":
            query = target or intent.raw
            info = self.web.wikipedia_search(query)
            return f"Here's what Wikipedia has on **{query}**, {user_name}:\n\n{info}"

        elif action == "get_weather":
            city = target or "London"
            info = self.web.get_weather(city)
            return f"Here's the weather forecast for **{city}**, {user_name}:\n\n{info}"

        elif action == "get_news":
            topic = target or ""
            info = self.web.get_news(topic)
            return f"Here are the top headlines right now, {user_name}:\n\n{info}"

        # ─── App Control ──────────────────────────────────────────────────────
        elif action == "open_app":
            app = target
            result = self.sys.launch_app_by_name(app)
            return result


        elif action == "close_app":
            app = target
            result = self.sys.close_application(app)
            return f"Closed **{app}** for you, {user_name}."

        # ─── File Operations (Least-Privilege Folder Allowlist) ───────────────
        elif action == "allow_folder":
            ok, msg = self.sys.allow_folder(target)
            return msg

        elif action == "list_allowed_folders":
            folders = self.sys.list_allowed_folders()
            return "Approved local folders:\n" + "\n".join(f"• `{f}`" for f in folders)

        elif action == "list_directory":
            path = target or "."
            result = self.sys.list_directory(path)
            gated = self._gate_folder_access(result, user_name, retry_cb=lambda p=path: self.sys.list_directory(p))
            if gated:
                return gated
            return f"Here's what's inside '{path}', {user_name}:\n\n{result}"

        elif action == "read_file":
            result = self.sys.read_file(target)
            gated = self._gate_folder_access(result, user_name, retry_cb=lambda t=target: self.sys.read_file(t))
            if gated:
                return gated
            return f"Here are the contents of '{target}', {user_name}:\n\n{result}"

        elif action == "summarize_file":
            result = self.sys.read_file(target)
            gated = self._gate_folder_access(
                result,
                user_name,
                retry_cb=lambda t=target: self.brain.think(f"Summarize this file concisely: {t}", context=self.sys.read_file(t)),
            )
            if gated:
                return gated
            if result.startswith(("⛔", "File not found", "Path is a directory", "File too large", "Error reading")):
                return result
            return self.brain.think(f"Summarize this file concisely: {target}", context=result)

        elif action == "search_files":
            result = self.sys.search_files(target)
            gated = self._gate_folder_access(result, user_name, retry_cb=lambda t=target: self.sys.search_files(t))
            if gated:
                return gated
            return f"Here are the matches I found for '{target}', {user_name}:\n\n{result}"

        elif action == "organize_files":
            preview = self.sys.organize_files(target, dry_run=True)
            gated = self._gate_folder_access(preview, user_name)
            if gated:
                return gated
            if preview.startswith(("Nothing to organize", "Directory not found")):
                return preview
            self.brain.pending_permission = {
                "subagent": "files",
                "action": f"Move & organize files inside `{target}`",
                "command": "",
                "internal_action": "organize_files",
                "payload": {"directory": target},
                "timestamp": datetime.datetime.now().isoformat(),
            }
            card = self.brain._format_permission_card("files", f"Organize files in {target}", "")
            return f"{preview}\n\nWant me to move these files into their subfolders, {user_name}?\n{card}"

        # ─── Terminal (Gated by Master Agent Authorization) ───────────────────
        elif action == "run_terminal":
            command = target or intent.raw
            self.brain.pending_permission = {
                "subagent": "terminal",
                "action": f"Execute terminal directive `{command}`",
                "command": command,
                "timestamp": datetime.datetime.now().isoformat()
            }
            card = self.brain._format_permission_card("terminal", f"Execute `{command}`", command)
            return (
                f"Before I run that command (`{command}`), could you confirm you'd like me to go ahead, {user_name}?\n"
                f"{card}"
            )

        # ─── Location ─────────────────────────────────────────────────────────
        elif action == "set_location":
            place = target or intent.raw
            result = self.web.set_custom_location(place)
            return result

        elif action == "get_location":
            info = self.web.get_location_string()
            return f"{info}"

        elif action == "get_local_weather":
            info = self.web.get_local_weather()
            return f"Here's what the weather's doing outside right now, {user_name}:\n\n{info}"

        # ─── Fetch URL ────────────────────────────────────────────────────────
        elif action == "fetch_url":
            url = target or intent.raw
            content = self.web.fetch_url(url)
            return content

        # ─── Clipboard ────────────────────────────────────────────────────────
        elif action == "get_clipboard":
            result = self.sys.get_clipboard()
            return f"{result}"

        elif action == "set_clipboard":
            result = self.sys.set_clipboard(target)
            return f"Copied to clipboard, {user_name}: '{target}'"

        # ─── Screenshot ───────────────────────────────────────────────────────
        elif action == "take_screenshot":
            result = self.sys.take_screenshot()
            return f"{result}"

        # ─── Volume ───────────────────────────────────────────────────────────
        elif action == "set_volume":
            if params.get("mute"):
                result = self.sys.set_volume(0)
            else:
                try:
                    level = int(target)
                except (ValueError, TypeError):
                    level = 50
                result = self.sys.set_volume(level)
            return self.brain.think("Volume control", context=result)

        # ─── Power Management (Gated by Master Agent Authorization) ───────────
        elif action in ("shutdown", "restart"):
            action_desc = "System Shutdown" if action == "shutdown" else "System Restart"
            flag = "/s" if action == "shutdown" else "/r"
            cmd = f"shutdown {flag} /t 60"
            self.brain.pending_permission = {
                "subagent": "system",
                "action": f"{action_desc} in 60 seconds",
                "command": cmd,
                "timestamp": datetime.datetime.now().isoformat()
            }
            card = self.brain._format_permission_card("system", f"Initiate {action_desc}", cmd)
            return (
                f"Just double-checking with you before doing anything drastic, {user_name}—are you sure you want to {action_desc.lower()} your PC?\n"
                f"{card}"
            )

        elif action == "cancel_shutdown":
            result = self.sys.cancel_shutdown()
            return f"Cancelled that, {user_name}: {result}"

        elif action == "lock_screen":
            result = self.sys.lock_screen()
            return f"Locked your workstation, {user_name}."

        # ─── Tasks & Reminders ────────────────────────────────────────────────
        elif action == "add_reminder":
            message = params.get("message", intent.raw)
            when = params.get("when", "in 5 minutes")
            result = self.tasks.add_reminder(message, when)
            return f"{result}"

        elif action == "add_task":
            result = self.tasks.add_task(target)
            return f"{result}"

        elif action == "list_tasks":
            result = self.tasks.list_tasks()
            return f"{result}"

        elif action == "complete_task":
            result = self.tasks.complete_task(target)
            return f"{result}"

        # ─── Memory ───────────────────────────────────────────────────────────
        elif action == "remember":
            fact = target or intent.raw
            item = self.brain.remember(fact)
            return f"Got it, {user_name}. Saved that under **{item['category']}** memory."

        elif action == "forget":
            query = target or intent.raw
            deleted = self.brain.forget(query)
            if not deleted:
                return f"I couldn't find any stored memory matching '{query}', {user_name}."
            summary = "\n".join(f"  • [{d['category']}] {d['content']}" for d in deleted)
            return f"Done, {user_name}—I removed {len(deleted)} memory item(s):\n{summary}"

        elif action == "forget_all":
            self.brain.pending_permission = {
                "subagent": "memory",
                "action": "Delete ALL long-term memories from local SQLite database",
                "command": "",
                "internal_action": "forget_all",
                "timestamp": datetime.datetime.now().isoformat(),
            }
            card = self.brain._format_permission_card("memory", "Delete ALL long-term memories", "")
            return (
                f"Just double-checking before wiping your saved memories, {user_name}—this can't be undone.\n"
                f"{card}"
            )

        elif action == "search_memory":
            query = target or intent.raw
            matches = self.brain.search_memory(query, limit=5)
            if not matches:
                return f"I didn't find any memories related to '{query}', {user_name}."
            lines = "\n".join(f"  • #{m['id']} [{m['category']}] {m['content']} (match {int(m['score']*100)}%)" for m in matches)
            return f"Here's what I remember about **{query}**, {user_name}:\n\n{lines}"

        elif action == "get_memory":
            items = self.brain.memory_store.long_term.list_memories(limit=12)
            if not items:
                return f"I don't have any long-term memories saved about you yet, {user_name}."
            fact_list = "\n".join(f"  • #{m['id']} [{m['category']}] {m['content']}" for m in items)
            return f"Here's what I've saved in your local memory, {user_name}:\n\n{fact_list}"

        # ─── Proactive Behavior (Phase 4) ─────────────────────────────────────
        elif action == "morning_briefing":
            return self.proactive.build_morning_briefing(use_llm=True)

        elif action == "set_news_topics":
            raw_topics = [t.strip() for t in (target or "").replace(" and ", ",").split(",") if t.strip()]
            saved = self.proactive.set_topics(raw_topics)
            return f"Got it, {user_name}. Your briefing topics are now set to: **{', '.join(saved)}**."

        elif action == "check_routines":
            alerts = self.proactive.check_routine_alerts()
            if not alerts:
                return f"Everything looks clear right now, {user_name}—no routine alerts or overdue nudges."
            return "Here are your current routine & task nudges:\n\n" + "\n".join(f"• {a['message']}" for a in alerts)

        # ─── Reset ────────────────────────────────────────────────────────────
        elif action == "reset_conversation":
            self.brain.reset_conversation()
            return f"Clean slate, {user_name}. What would you like to talk about?"

        # ─── Fun ──────────────────────────────────────────────────────────────
        elif action == "tell_joke":
            return self.brain.think("Tell me a clever, witty joke.")

        elif action == "flip_coin":
            result = random.choice(["Heads", "Tails"])
            return f"🪙 The coin shows: **{result}**, {user_name}."

        elif action == "roll_dice":
            result = random.randint(1, 6)
            return f"🎲 You rolled a **{result}**, {user_name}."

        # ─── Greeting ─────────────────────────────────────────────────────────
        elif action == "greeting":
            now = datetime.datetime.now()
            hour = now.hour
            if hour < 12:
                time_greet = "Good morning"
            elif hour < 17:
                time_greet = "Good afternoon"
            else:
                time_greet = "Good evening"
            return self.brain.think(f"{time_greet}, greet me back.")

        # ─── Exit ─────────────────────────────────────────────────────────────
        elif action == "exit":
            return f"Take care, {user_name}! Just give me a shout whenever you need me."

        # ─── Chat (AI fallback) ───────────────────────────────────────────────
        else:
            return self.brain.think(intent.raw, files=files)
