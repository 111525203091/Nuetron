"""
JARVIS CLI Interface — Terminal-based interactive mode
"""

import sys
import threading
from typing import Optional

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.text import Text
    from rich.prompt import Prompt
    from rich.markdown import Markdown
    from rich.live import Live
    from rich.spinner import Spinner
    from rich import print as rprint
    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False

from core.config import JARVIS_NAME, WAKE_WORD
from core.identity import get_active_user_name, get_user_profile
from core.audit import get_audit_logger
from core.brain import JarvisBrain
from core.voice import VoiceEngine
from core.intent_parser import IntentParser
from core.dispatcher import Dispatcher
from core.logger import log


BANNER = r"""
     ██╗ █████╗ ██████╗ ██╗   ██╗██╗███████╗
     ██║██╔══██╗██╔══██╗██║   ██║██║██╔════╝
     ██║███████║██████╔╝██║   ██║██║███████╗
██   ██║██╔══██║██╔══██╗╚██╗ ██╔╝██║╚════██║
╚█████╔╝██║  ██║██║  ██║ ╚████╔╝ ██║███████║
 ╚════╝ ╚═╝  ╚═╝╚═╝  ╚═╝  ╚═══╝  ╚═╝╚══════╝
     Ultron — Conversational Personal AI
"""

HELP_TEXT = """
┌─ Ultron Commands ──────────────────────────────────────┐
│  /voice        — Toggle mic voice input                │
│  /wake         — Toggle "Hey Ultron" wake-word mode    │
│  /ptt          — Push-to-talk (listen once on demand)  │
│  /speak        — Toggle spoken TTS output              │
│  /email <addr> — Set your email (updates your name)    │
│  /remember <x> — Save a long-term memory               │
│  /forget <q>   — Forget matching memory (#id or text)  │
│  /memories [q] — List or search long-term memories     │
│  /briefing     — Run your morning briefing             │
│  /alerts       — Check routine & task alerts           │
│  /stop         — Immediate Stop / Kill Switch          │
│  /audit        — Show recent action audit log          │
│  /web          — Open the Flask+SocketIO HUD           │
│  /history      — Show conversation history             │
│  /tasks        — List all tasks and reminders          │
│  /sysinfo      — System status report                  │
│  /reset        — Clear conversation context            │
│  /help         — Show this help                        │
│  /exit         — Exit Ultron                           │
│                                                        │
│  Or just type naturally — Ultron understands you!      │
└────────────────────────────────────────────────────────┘
"""


class CLIInterface:
    """Terminal interface for Ultron with wake word, push-to-talk, and text fallback."""

    def __init__(self, brain: JarvisBrain, voice: Optional[VoiceEngine] = None):
        self.brain = brain
        self.voice = voice
        self.dispatcher = Dispatcher(brain, on_reminder=self._on_reminder, voice=voice)
        self.audit = get_audit_logger()
        self.voice_input_enabled = False
        self.wake_word_enabled = False
        self.voice_output_enabled = voice is not None and voice.tts_available

        if RICH_AVAILABLE:
            self.console = Console()
        else:
            self.console = None

    def _print(self, text: str, style: str = ""):
        if self.console:
            self.console.print(text, style=style)
        else:
            print(text)

    def _print_banner(self):
        user_name = get_active_user_name()
        if self.console:
            self.console.print(BANNER, style="bold cyan")
            self.console.print(
                f"  Hey {user_name}—{JARVIS_NAME} is ready.\n",
                style="bold green"
            )
        else:
            print(BANNER)
            print(f"  Hey {user_name}—{JARVIS_NAME} is ready.\n")

    def _print_jarvis(self, text: str):
        """Print JARVIS response with formatting."""
        if self.console:
            panel = Panel(
                Markdown(text),
                title=f"[bold cyan]{JARVIS_NAME}[/bold cyan]",
                border_style="cyan",
                padding=(0, 1)
            )
            self.console.print(panel)
        else:
            print(f"\n[JARVIS]: {text}\n")

    def _speak(self, text: str):
        """Speak text if voice output is enabled."""
        if self.voice_output_enabled and self.voice:
            self.voice.speak(text)

    def _on_reminder(self, message: str, remind_at):
        """Called when a reminder fires."""
        user_name = get_active_user_name()
        alert = f"⏰ REMINDER: {message}"
        self._print(f"\n{alert}", style="bold yellow")
        self._speak(f"Hey {user_name}, quick reminder: {message}")

    def _get_input(self) -> Optional[str]:
        """Get user input (wake word, voice mic, or text fallback)."""
        user_name = get_active_user_name()
        if self.wake_word_enabled and self.voice and self.voice.mic_available:
            self._print(f"👂 Listening for 'Hey {WAKE_WORD}'...", style="dim")
            remainder = self.voice.wait_for_wake_word()
            if remainder is None:
                return None
            if remainder:
                self._print(f"[You]: {remainder}", style="green")
                return remainder
            self._speak("Yes?")
            self._print("🎤 Listening for your request...", style="cyan")
            text = self.voice.listen()
            if text:
                self._print(f"[You]: {text}", style="green")
                return text
            return None
        elif self.voice_input_enabled and self.voice and self.voice.mic_available:
            self._print("🎤 Listening...", style="dim")
            text = self.voice.listen()
            if text:
                self._print(f"[You]: {text}", style="green")
                return text
            return None
        else:
            if self.console:
                return Prompt.ask(f"[bold green]{user_name}[/bold green]")
            else:
                try:
                    return input(f"\n{user_name}> ").strip()
                except (EOFError, KeyboardInterrupt):
                    return "/exit"

    def _handle_command(self, text: str) -> bool:
        """
        Handle CLI slash commands.
        Returns True if handled (don't pass to dispatcher).
        """
        raw = text.strip()
        cmd = raw.lower()
        user_name = get_active_user_name()

        if cmd == "/exit" or cmd == "/quit":
            self._print_jarvis(f"Take care, {user_name}!")
            self._speak(f"Take care, {user_name}.")
            return True

        elif cmd == "/help":
            self._print(HELP_TEXT, style="dim")
            return True

        elif cmd == "/stop":
            if self.voice:
                self.voice.stop_speaking()
            msg = self.brain.trigger_stop("CLI /stop command")
            self._print_jarvis(msg)
            return True

        elif cmd.startswith("/email"):
            parts = raw.split(None, 1)
            if len(parts) < 2:
                prof = get_user_profile().to_dict()
                self._print(f"Active profile: {prof['name']} ({prof['email'] or 'no email set'})", style="cyan")
            else:
                ok, res = get_user_profile().set_email(parts[1])
                if ok:
                    self._print_jarvis(f"Updated—nice to meet you properly, {res}!")
                else:
                    self._print(res, style="yellow")
            return True

        elif cmd.startswith("/remember"):
            content = raw[9:].strip()
            if not content:
                self._print("Usage: /remember <fact, preference, habit, person, or project>", style="yellow")
            else:
                item = self.brain.remember(content)
                self._print_jarvis(f"Saved under **{item['category']}** (#{item['id']}): {item['content']}")
            return True

        elif cmd.startswith("/forget"):
            query = raw[7:].strip()
            if not query:
                self._print("Usage: /forget <memory id or description>", style="yellow")
            else:
                deleted = self.brain.forget(query)
                if deleted:
                    self._print_jarvis("Removed:\n" + "\n".join(f"• #{d['id']} {d['content']}" for d in deleted))
                else:
                    self._print(f"No stored memory matched '{query}'.", style="dim")
            return True

        elif cmd.startswith("/memories"):
            query = raw[9:].strip()
            items = self.brain.search_memory(query, limit=10) if query else self.brain.memory_store.long_term.list_memories(limit=15)
            if not items:
                self._print("No memories found.", style="dim")
            else:
                for m in items:
                    score_txt = f" ({int(m['score']*100)}%)" if "score" in m else ""
                    self._print(f"  #{m['id']} [{m['category']}] {m['content']}{score_txt}", style="cyan")
            return True

        elif cmd == "/briefing":
            self._print_jarvis(self.dispatcher.proactive.build_morning_briefing(use_llm=True))
            return True

        elif cmd == "/alerts":
            alerts = self.dispatcher.proactive.check_routine_alerts()
            if not alerts:
                self._print("No routine or task alerts right now.", style="dim")
            else:
                for a in alerts:
                    self._print(f"• {a['message']}", style="yellow")
            return True

        elif cmd == "/audit":
            entries = self.audit.recent(10)
            if not entries:
                self._print("No audit entries yet.", style="dim")
            else:
                for e in entries:
                    self._print(f"[{e['timestamp'][11:19]}] ({e['stage']}) {e['event']}: {e['detail'][:80]}", style="dim")
            return True

        elif cmd == "/wake":
            if not self.voice or not self.voice.mic_available:
                self._print("⚠ Microphone unavailable — staying in text mode.", style="yellow")
            else:
                self.wake_word_enabled = not self.wake_word_enabled
                status = "ON" if self.wake_word_enabled else "OFF"
                self._print(f"👂 Wake word ('Hey {WAKE_WORD}'): {status}", style="cyan")
            return True

        elif cmd == "/ptt":
            if not self.voice or not self.voice.mic_available:
                self._print("⚠ Microphone unavailable — type your message instead.", style="yellow")
            else:
                self._print("🎤 Push-to-Talk active — speak now...", style="cyan")
                spoken_cmd = self.voice.listen(timeout=8, phrase_limit=15)
                if spoken_cmd:
                    self._print(f"[You]: {spoken_cmd}", style="green")
                    intent = IntentParser.parse(spoken_cmd)
                    response = self.dispatcher.dispatch(intent)
                    self._print_jarvis(response)
                    self._speak(response)
                else:
                    self._print("Didn't catch anything—try again whenever you're ready.", style="dim")
            return True

        elif cmd == "/voice":
            if not self.voice or not self.voice.mic_available:
                self._print("⚠ Microphone not available.", style="yellow")
            else:
                self.voice_input_enabled = not self.voice_input_enabled
                status = "ON" if self.voice_input_enabled else "OFF"
                self._print(f"🎤 Voice input: {status}", style="cyan")
            return True

        elif cmd == "/speak":
            self.voice_output_enabled = not self.voice_output_enabled
            status = "ON" if self.voice_output_enabled else "OFF"
            self._print(f"🔊 Voice output: {status}", style="cyan")
            return True

        elif cmd == "/history":
            history = self.brain.get_history()
            if not history:
                self._print("No conversation history yet.", style="dim")
            else:
                for msg in history[-20:]:
                    role_style = "cyan" if msg["role"] == "jarvis" else "green"
                    self._print(
                        f"[{msg['role'].upper()}]: {msg['content'][:200]}",
                        style=role_style
                    )
            return True

        elif cmd == "/tasks":
            result = self.dispatcher.tasks.list_tasks()
            self._print(result)
            return True

        elif cmd == "/sysinfo":
            from skills.system_skills import SystemSkills
            info = SystemSkills.get_system_info()
            self._print(info)
            return True

        elif cmd == "/reset":
            self.brain.reset_conversation()
            self._print(f"Clean slate, {user_name}.", style="cyan")
            return True

        elif cmd == "/web":
            import webbrowser
            from core.config import WEB_HOST, WEB_PORT
            url = f"http://{WEB_HOST}:{WEB_PORT}"
            webbrowser.open(url)
            self._print(f"Opening web interface: {url}", style="cyan")
            return True

        return False

    def run(self):
        """Start the CLI interface main loop."""
        self._print_banner()
        self._print(HELP_TEXT, style="dim")

        # Greet on startup
        greeting = self.brain.think(
            "I just started up. Greet the user briefly and mention you're ready."
        )
        self._print_jarvis(greeting)
        self._speak(greeting)

        while True:
            try:
                user_input = self._get_input()

                if not user_input or not user_input.strip():
                    continue

                text = user_input.strip()

                # Handle slash commands
                if text.startswith("/"):
                    if self._handle_command(text):
                        if text.lower() in ["/exit", "/quit"]:
                            break
                        continue

                # Show thinking spinner
                if self.console:
                    with self.console.status("[cyan]Thinking...[/cyan]", spinner="dots"):
                        intent = IntentParser.parse(text)
                        response = self.dispatcher.dispatch(intent)
                else:
                    intent = IntentParser.parse(text)
                    response = self.dispatcher.dispatch(intent)

                self._print_jarvis(response)
                self._speak(response)

                # Check for exit action
                if intent.action == "exit":
                    break

            except KeyboardInterrupt:
                self._print("\n\n[Interrupted]", style="yellow")
                farewell = f"Catch you later, {get_active_user_name()}."
                self._print_jarvis(farewell)
                self._speak(farewell)
                break
            except Exception as e:
                log.error("CLI error: %s", str(e))
                self._print(f"⚠ Error: {str(e)}", style="red")
