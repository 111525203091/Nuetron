"""
JARVIS Dispatcher — Routes intents to skills and returns responses
"""

import random
import datetime
from typing import Optional, Callable

from core.config import OWNER_NAME
from core.brain import JarvisBrain
from core.intent_parser import Intent
from core.logger import log
from skills.system_skills import SystemSkills
from skills.web_skills import WebSkills
from skills.task_skills import TaskSkills


class Dispatcher:
    """Routes parsed intents to the appropriate JARVIS skill."""

    def __init__(self, brain: JarvisBrain, on_reminder: Optional[Callable] = None):
        self.brain = brain
        self.sys = SystemSkills()
        self.web = WebSkills()
        self.tasks = TaskSkills(on_reminder=on_reminder)
        log.info("Dispatcher initialized.")

    def dispatch(self, intent: Intent, files: Optional[list] = None) -> str:
        """
        Route an intent to the appropriate handler and return a response.
        """
        action = intent.action
        target = intent.target
        params = intent.params

        log.info("Dispatching action: %s | target: %s", action, target)

        # ─── Time / Date ──────────────────────────────────────────────────────
        if action == "get_time":
            import datetime as _dt
            now = _dt.datetime.now()
            return f"It's **{now.strftime('%I:%M %p')}** right now, {OWNER_NAME}."

        elif action == "get_date":
            import datetime as _dt
            now = _dt.datetime.now()
            return f"Today is **{now.strftime('%A, %B %d, %Y')}**, {OWNER_NAME}."

        # ─── System Info ──────────────────────────────────────────────────────
        elif action == "get_system_info":
            info = self.sys.get_system_info()
            return f"Here's how your system is looking right now, {OWNER_NAME}:\n\n{info}"

        elif action == "get_uptime":
            info = self.sys.get_uptime()
            return f"Your PC has been up for {info}, {OWNER_NAME}."

        elif action == "get_processes":
            info = self.sys.get_running_processes()
            return f"Here are the most active apps running right now, {OWNER_NAME}:\n\n{info}"

        elif action == "get_network_info":
            info = self.sys.get_network_info()
            return f"Here's your current network status, {OWNER_NAME}:\n\n{info}"

        # ─── Web / Info ───────────────────────────────────────────────────────
        elif action == "get_public_ip":
            info = self.web.get_public_ip()
            return f"Your public IP address is {info}, {OWNER_NAME}."

        elif action == "check_internet":
            info = self.web.check_internet()
            return f"Your connection looks solid, {OWNER_NAME}: {info}"

        elif action == "search_web":
            query = target or intent.raw
            info = self.web.search_web(query, open_browser=False)
            return f"Here's what I found for **{query}**, {OWNER_NAME}:\n\n{info}"

        elif action == "open_url":
            url = target or intent.raw
            result = self.web.open_url(url)
            return f"Opening that link for you now, {OWNER_NAME}."

        elif action == "wikipedia":
            query = target or intent.raw
            info = self.web.wikipedia_search(query)
            return f"Here's what Wikipedia has on **{query}**, {OWNER_NAME}:\n\n{info}"

        elif action == "get_weather":
            city = target or "London"
            info = self.web.get_weather(city)
            return f"Here's the weather forecast for **{city}**, {OWNER_NAME}:\n\n{info}"

        elif action == "get_news":
            topic = target or ""
            info = self.web.get_news(topic)
            return f"Here are the top headlines right now, {OWNER_NAME}:\n\n{info}"

        # ─── App Control ──────────────────────────────────────────────────────
        elif action == "open_app":
            app = target
            result = self.sys.launch_app_by_name(app)
            return result


        elif action == "close_app":
            app = target
            result = self.sys.close_application(app)
            return f"Closed **{app}** for you, {OWNER_NAME}."

        # ─── File Operations ──────────────────────────────────────────────────
        elif action == "list_directory":
            path = target or "."
            result = self.sys.list_directory(path)
            return f"Here's what's inside '{path}', {OWNER_NAME}:\n\n{result}"

        elif action == "read_file":
            result = self.sys.read_file(target)
            return f"Here are the contents of '{target}', {OWNER_NAME}:\n\n{result}"

        elif action == "search_files":
            result = self.sys.search_files(target)
            return f"Here are the matches I found for '{target}', {OWNER_NAME}:\n\n{result}"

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
                f"Before I run that command (`{command}`), could you confirm you'd like me to go ahead, {OWNER_NAME}?\n"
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
            return f"Here's what the weather's doing outside right now, {OWNER_NAME}:\n\n{info}"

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
            return f"Copied to clipboard, {OWNER_NAME}: '{target}'"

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
                f"Just double-checking with you before doing anything drastic, {OWNER_NAME}—are you sure you want to {action_desc.lower()} your PC?\n"
                f"{card}"
            )

        elif action == "cancel_shutdown":
            result = self.sys.cancel_shutdown()
            return f"Cancelled that, {OWNER_NAME}: {result}"

        elif action == "lock_screen":
            result = self.sys.lock_screen()
            return f"Locked your workstation, {OWNER_NAME}."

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
            self.brain.remember(fact)
            return f"Got it, {OWNER_NAME}. I'll keep that in mind."

        elif action == "get_memory":
            facts = self.brain.memory.get("facts", [])
            if not facts:
                return f"I don't have any specific facts stored about you yet, {OWNER_NAME}."
            fact_list = "\n".join(f"  • {f['fact']}" for f in facts[-10:])
            return self.brain.think(f"What do you know about {OWNER_NAME}?", context=f"Stored facts:\n{fact_list}")

        # ─── Reset ────────────────────────────────────────────────────────────
        elif action == "reset_conversation":
            self.brain.reset_conversation()
            return f"Clean slate, {OWNER_NAME}. What would you like to talk about?"

        # ─── Fun ──────────────────────────────────────────────────────────────
        elif action == "tell_joke":
            return self.brain.think("Tell me a clever, witty joke.")

        elif action == "flip_coin":
            result = random.choice(["Heads", "Tails"])
            return f"🪙 The coin shows: **{result}**, {OWNER_NAME}."

        elif action == "roll_dice":
            result = random.randint(1, 6)
            return f"🎲 You rolled a **{result}**, {OWNER_NAME}."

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
            return f"Goodbye, {OWNER_NAME}. All systems standing by. Signing off."

        # ─── Chat (AI fallback) ───────────────────────────────────────────────
        else:
            return self.brain.think(intent.raw, files=files)
