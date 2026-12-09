"""
JARVIS Intent Parser — Parses user commands into structured intents
"""

import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Intent:
    action: str           # e.g. "open_app", "search_web", "get_weather", "chat"
    target: str = ""      # e.g. "chrome", "python tutorials"
    params: dict = field(default_factory=dict)
    raw: str = ""         # original input


class IntentParser:
    """
    Rule-based intent parser for fast, skill-routing decisions.
    Falls back to JARVIS Brain (Gemini) for anything it doesn't recognize.
    """

    # ─── Command Patterns ─────────────────────────────────────────────────────

    PATTERNS = [
        # Time / Date
        (r"\b(what(?:'s| is) the time|current time|tell me the time)\b", "get_time", {}),
        (r"\b(what(?:'s| is) (today'?s? )?(date|day))\b", "get_date", {}),
        (r"\b(what time is it)\b", "get_time", {}),

        # System info
        (r"\b(system (info|status|specs|information))\b", "get_system_info", {}),
        (r"\b(cpu|memory|ram) (usage|status|info)\b", "get_system_info", {}),
        (r"\b(battery (level|status|info))\b", "get_system_info", {}),
        (r"\b(how much (ram|memory|disk|storage))\b", "get_system_info", {}),
        (r"\b(uptime)\b", "get_uptime", {}),
        (r"\b(running processes|top processes)\b", "get_processes", {}),
        (r"\b(network (info|status|details))\b", "get_network_info", {}),
        (r"\b(public ip|my ip|ip address)\b", "get_public_ip", {}),
        (r"\b(internet (status|connection|online))\b", "check_internet", {}),

        # Terminal / Shell Commands (require explicit command trigger so natural English isn't hijacked)
        (r"^(?:run|execute|exec)\s*:\s*(.+)", "run_terminal", {"group": 1}),
        (r"^(?:run|execute|exec)\s+(?:the\s+)?(?:command|in\s+terminal|in\s+shell)\s*[:,]?\s*(.+)", "run_terminal", {"group": 1}),
        (r"^(?:run|execute|exec)\s+((?:ipconfig|ifconfig|dir|ls|ping|whoami|git|pip|npm|npx|node|python|curl|systeminfo|tasklist|netstat|tree|echo|cat|type|mkdir|rmdir)\b.*)", "run_terminal", {"group": 1}),
        (r"^(?:terminal|shell|powershell|cmd)\s*:\s*(.+)", "run_terminal", {"group": 1}),
        (r"\b(?:in\s+terminal|using\s+terminal|via\s+terminal)\s*[:,]?\s*(.+)", "run_terminal", {"group": 1}),
        # Direct CLI commands
        (r"^(?:ipconfig|ifconfig|dir|ls|ping\b|whoami|git\b|pip\b|npm\b|npx\b|node\b|python\b|curl\b|systeminfo|tasklist|netstat|tree\b|echo\b|cat\b|type\b|mkdir\b|rmdir\b)(?:[\s].*)?$", "run_terminal", {"raw_target": True}),

        # App control (GUI apps, websites, tools) — bounded & excludes conversational phrases
        (r"^(?:(?:can you|could you|please|ultron|jarvis)\s+)*(?:open|launch|start)\s+(?:up\s+|the\s+|app\s+|application\s+)?(?!up\s+about|a\s+conversation|to\s+feedback|telling\b|talking\b)([a-zA-Z0-9._\-+ ]{1,40}?)(?:\s+(?:app|application|browser|for me|please))*$", "open_app", {"group": 1}),
        (r"^(?:(?:can you|could you|please|ultron|jarvis)\s+)*(?:close|kill|quit|exit|terminate)\s+(?:the\s+|app\s+|application\s+)?([a-zA-Z0-9._\-+ ]{1,40}?)(?:\s+(?:app|application|for me|please))*$", "close_app", {"group": 1}),


        # Search & Summarize — anchored so conversational "I find..." / "look up to..." stays conversational
        (r"^(?:(?:can you|could you|please|ultron|jarvis)\s+)*(?:summarize|research)\s+(?:the\s+)?(?:web|search)(?:\s+results)?\s+(?:for|about)\s+(.+)", "summarize_search", {"group": 1}),
        (r"^(?:(?:can you|could you|please|ultron|jarvis)\s+)*(?:search(?:\s+the\s+web)?\s+for|search\s+for|google|look\s+up)\s+(.+)", "search_web", {"group": 1}),
        (r"^(?:open\s+(https?://\S+|www\.\S+))$", "open_url", {"group": 1}),

        # Proactive Briefings, Routine Alerts & News Topics
        (r"^(?:give\s+me\s+(?:my\s+)?|run\s+|start\s+)?(?:morning\s+briefing|daily\s+briefing|daily\s+digest|catch\s+me\s+up)\??$", "morning_briefing", {}),
        (r"^(?:set|update)\s+(?:my\s+)?(?:briefing|news)\s+topics?\s+(?:to\s+)?(.+)", "set_news_topics", {"group": 1}),
        (r"^(?:check\s+(?:my\s+)?routines|routine\s+alerts|any\s+proactive\s+alerts|what\s+should\s+i\s+do\s+next)\??$", "check_routines", {}),

        # Cloud Calendar & Email (Google + Microsoft)
        (r"^(?:(?:check|show|what(?:'s| is)\s+on)\s+)?(?:my\s+)?(?:(google|microsoft|outlook)\s+)?(?:calendar|upcoming\s+events|schedule)(?:\s+for\s+(?:today|tomorrow|this\s+week))?\??$", "calendar_list", {"group": 1}),
        (r"^(?:(?:check|read|show)\s+)?(?:my\s+)?(?:unread\s+)?(?:(google|gmail|microsoft|outlook)\s+)?(?:emails?|inbox|messages)\??$", "email_list", {"group": 1}),
        (r"^(?:send\s+(?:an\s+)?email(?:\s+via\s+(google|gmail|microsoft|outlook))?\s+to)\s+([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})\s+(?:about|subject)\s+(.+?)\s*:\s*([\s\S]+)$", "email_send", {"email_send": True}),

        # Smart Home (Home Assistant) — match explicit entity IDs or device nouns so idioms stay conversational
        (r"^(?:list\s+smart\s+home\s+devices|smart\s+home\s+status|home\s+assistant\s+devices|show\s+smart\s+devices)\??$", "home_devices", {}),
        (r"^(?:please\s+)?turn\s+(on|off)\s+(?:the\s+)?((?:[a-zA-Z0-9_]+\.[a-zA-Z0-9_]+|.*?\b(?:light|lights|lamp|lamps|fan|fans|switch|switches|plug|plugs|ac|thermostat|heater|lock|door|garage|blinds|curtains|tv|speaker|outlet|humidifier|purifier)\b.*?))$", "home_control", {"home_action": True}),

        # Notes & Sandboxed Code Execution
        (r"^(?:take\s+a\s+note|save\s+note|note\s+down)\s*[:,]?\s*(.+)", "save_note", {"group": 1}),
        (r"^(?:show\s+my\s+notes|list\s+(?:my\s+)?notes|my\s+notes)\??$", "list_notes", {}),
        (r"^(?:read|open|show)\s+note\s+(.+)", "read_note", {"group": 1}),
        (r"^(?:run\s+(?:python|code)\s+in\s+sandbox|sandbox\s+python|run\s+sandbox)\s*:\s*([\s\S]+)$", "run_python_sandbox", {"group": 1}),

        # Wikipedia — explicit keyword only
        (r"^(?:wikipedia|wiki)\s+(.+)", "wikipedia", {"group": 1}),

        # Weather — explicit weather queries only (avoid hijacking "weather the storm")
        (r"^(?:what(?:'s| is)\s+the\s+|check\s+(?:the\s+)?)?(?:weather|temperature|forecast)(?:\s+(?:today|tomorrow|right now))?\s+in\s+(.+?)\??$", "get_weather", {"group": 1}),
        (r"^(?:what(?:'s| is)\s+the\s+|check\s+(?:the\s+)?)?(?:weather|temperature|forecast)(?:\s+(?:today|tomorrow|right now))?\??$", "get_weather", {}),

        # News — explicit news request only (avoid hijacking "I got good news")
        (r"^(?:(?:get|show|give me|what(?:'s| is)(?:\s+the)?)\s+)?(?:latest\s+)?(?:news|headlines)\s+about\s+(.+?)\??$", "get_news", {"group": 1}),
        (r"^(?:(?:get|show|give me|what(?:'s| is)(?:\s+the)?)\s+)?(?:latest\s+)?(?:news|headlines)\??$", "get_news", {}),

        # Tasks / Reminders
        (r"\b(remind me to|set a reminder to) (.+?) (in|at) (.+)", "add_reminder", {"msg_group": 2, "time_group": 3}),
        (r"^(?:add\s+a?\s*task|create\s+a?\s*task)\s+(.+)", "add_task", {"group": 1}),
        (r"^(?:list\s+tasks|show\s+(?:my\s+)?tasks|what\s+are\s+my\s+tasks)\??$", "list_tasks", {}),
        (r"^(?:complete|done|finish)\s+task\s+(.+)", "complete_task", {"group": 1}),

        # File operations & Least-Privilege Folder Permissions
        (r"^(?:allow\s+folder|grant\s+access\s+to\s+folder|approve\s+folder)\s+(.+)", "allow_folder", {"group": 1}),
        (r"^(?:list\s+allowed\s+folders|approved\s+folders|folder\s+permissions)\??$", "list_allowed_folders", {}),
        (r"^(?:summarize|explain)\s+file\s+(.+)", "summarize_file", {"group": 1}),
        (r"^(?:organize|clean\s+up)\s+files\s+in\s+(.+)", "organize_files", {"group": 1}),
        (r"\b(list|show|ls) (files|directory|folder)(?: in (.+))?", "list_directory", {"group": 3}),
        (r"\b(read|open|show) file (.+)", "read_file", {"group": 2}),
        (r"\bsearch files? (?:for )?(.+)", "search_files", {"group": 1}),

        # Clipboard — avoid hijacking "copy and paste this"
        (r"^(?:what(?:'s| is)\s+in\s+(?:the\s+)?clipboard|show\s+clipboard|read\s+clipboard|get\s+clipboard)$", "get_clipboard", {}),
        (r"^copy\s+(.+?)\s+to\s+clipboard$", "set_clipboard", {"group": 1}),

        # Screenshot
        (r"\b(take|capture) (a )?screenshot\b", "take_screenshot", {}),

        # Volume
        (r"\bset volume to (\d+)\b", "set_volume", {"group": 1}),
        (r"^(?:please\s+)?(mute|unmute)(?:\s+(?:volume|audio|sound|pc))?$", "set_volume", {"mute": True}),

        # Power — standalone commands only so "reboot my career" stays conversational
        (r"^(?:please\s+)?(shutdown|shut down|power off)(?:\s+(?:pc|computer|system|windows))?$", "shutdown", {}),
        (r"^(?:please\s+)?(restart|reboot)(?:\s+(?:pc|computer|system|windows))?$", "restart", {}),
        (r"^cancel (shutdown|restart)$", "cancel_shutdown", {}),
        (r"^(?:please\s+)?lock (screen|workstation|computer|pc)$", "lock_screen", {}),

        # Memory — explicit command only (avoid hijacking "Do you remember that time...")
        (r"^(?:please\s+)?(?:remember\s+that|keep\s+in\s+mind\s+that|don'?t\s+forget\s+that)\s+(.+)", "remember", {"group": 1}),
        (r"^(?:please\s+)?(?:forget\s+(?:everything|all(?:\s+memories)?))$", "forget_all", {}),
        (r"^(?:please\s+)?(?:forget\s+(?:that|about|my)|delete\s+memory|remove\s+memory)\s+(.+)", "forget", {"group": 1}),
        (r"^(?:what do you (?:know|remember) about me|show\s+(?:my\s+)?memories|list\s+(?:my\s+)?memories)\??$", "get_memory", {}),
        (r"^(?:search\s+memories\s+for|what\s+do\s+you\s+remember\s+about)\s+(.+?)\??$", "search_memory", {"group": 1}),

        # Conversation reset — require explicit intent, not just "start over" mid-sentence
        (r"^(?:reset|clear|wipe|erase)\s+(?:the\s+)?(?:conversation|chat|history|memory)$", "reset_conversation", {}),
        (r"^(?:start|begin)\s+(?:a\s+)?(?:new|fresh)\s+(?:conversation|chat|session)$", "reset_conversation", {}),

        # Jokes / fun
        (r"^(?:tell me a joke|make me laugh)\??$", "tell_joke", {}),
        (r"^(?:flip a coin|toss a coin)\??$", "flip_coin", {}),
        (r"^(?:roll (?:a )?dice?)\??$", "roll_dice", {}),

        # Location — explicit only (avoid hijacking "I'm in a tough spot")
        (r"^(?:set|change|update)\s+(?:my\s+)?location\s+(?:to\s+)?(.+)", "set_location", {"group": 1}),
        (r"^(?:my\s+location\s+is|i\s+live\s+in)\s+(.+)", "set_location", {"group": 1}),
        (r"^(?:where am i|what(?:'s| is) my location|current location|detect location|what city am i in|what country am i in)\??$", "get_location", {}),
        (r"^(?:local weather|weather here|weather at my location|weather near me)\??$", "get_local_weather", {}),

        # Fetch URL content
        (r"\b(?:fetch|read|scrape|get content of|open url)\s+(https?://\S+|www\.\S+)", "fetch_url", {"group": 1}),

        # Kill Switch / Stop
        (r"^(?:stop|halt|abort|kill switch|stop talking|cancel everything)[!.\s]*$", "stop", {}),

        # User Email Identity
        (r"^(?:my\s+email\s+is|set\s+my\s+email\s+to|use\s+email|i(?:'m|\s+am)\s+signed\s+in\s+as)\s+([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})[!.\s]*$", "set_email", {"group": 1}),

        # Greetings — standalone short greetings only; longer intros ("Hi, tell me about yourself") go to AI Brain
        (r"^(?:hello|hi|hey|good morning|good afternoon|good evening|greetings)(?:[,\s]+(?:ultron|jarvis|there|sir))?[!.\s]*$", "greeting", {}),

        # Exit — standalone farewells only
        (r"^(?:goodbye|bye|see you|exit|quit|shutdown (?:jarvis|ultron))(?:\s+(?:jarvis|ultron))?[!.\s]*$", "exit", {}),
    ]

    @classmethod
    def parse(cls, text: str) -> Intent:
        """
        Parse user input into an Intent.
        Returns an Intent with action='chat' if no pattern matches.
        """
        text_clean = text.strip() if isinstance(text, str) else str(text or "")
        text_lower = text_clean.lower()

        # Allow sandbox code blocks & email drafts even if over 400 chars
        sb_match = re.match(r"^(?:run\s+(?:python|code)\s+in\s+sandbox|sandbox\s+python|run\s+sandbox)\s*:\s*([\s\S]+)$", text_clean, re.IGNORECASE)
        if sb_match:
            return Intent(action="run_python_sandbox", target=sb_match.group(1).strip(), params={}, raw=text_clean)

        # Security & Performance: Inputs over 400 chars are conversational prompts or code,
        # route directly to AI brain without expensive regex scanning
        if len(text_clean) > 400:
            return Intent(action="chat", target="", params={}, raw=text_clean)

        for pattern, action, config in cls.PATTERNS:
            match = re.search(pattern, text_lower, re.IGNORECASE)
            if match:
                params = {}
                target = ""

                if config.get("email_send"):
                    params["provider"] = (text_clean[match.start(1):match.end(1)].strip() if match.group(1) else "")
                    params["to"] = text_clean[match.start(2):match.end(2)].strip()
                    params["subject"] = text_clean[match.start(3):match.end(3)].strip()
                    params["body"] = text_clean[match.start(4):match.end(4)].strip()
                    target = params["to"]
                elif config.get("home_action"):
                    params["state"] = match.group(1).lower()
                    target = text_clean[match.start(2):match.end(2)].strip()
                elif config.get("raw_target"):
                    target = text_clean
                elif "group" in config:
                    try:
                        if match.group(config["group"]) is not None:
                            span = match.span(config["group"])
                            target = text_clean[span[0]:span[1]].strip()
                    except IndexError:
                        pass

                # Special: reminder has two groups
                if "msg_group" in config and "time_group" in config:
                    try:
                        span_msg = match.span(config["msg_group"])
                        params["message"] = text_clean[span_msg[0]:span_msg[1]].strip()
                        time_start = match.start(config["time_group"])
                        params["when"] = text_clean[time_start:].strip()
                    except IndexError:
                        pass

                if "mute" in config:
                    params["mute"] = config["mute"]

                return Intent(
                    action=action,
                    target=target,
                    params=params,
                    raw=text_clean
                )

        # No pattern matched — send to AI brain
        return Intent(action="chat", target="", params={}, raw=text)
