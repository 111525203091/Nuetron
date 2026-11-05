"""
JARVIS - Just A Rather Very Intelligent System
Core configuration and constants
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables
BASE_DIR = Path(__file__).parent.parent
load_dotenv(BASE_DIR / ".env")

# ─── API Keys ───────────────────────────────────────────────────────────────
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
XAI_API_KEY    = os.getenv("XAI_API_KEY", "")
WOLFRAM_APP_ID = os.getenv("WOLFRAM_APP_ID", "")
WEATHER_API_KEY   = os.getenv("WEATHER_API_KEY", "")
NVIDIA_API_KEY    = os.getenv("NVIDIA_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# ─── NVIDIA NIM ───────────────────────────────────────────────────────────────
NVIDIA_BASE_URL   = "https://integrate.api.nvidia.com/v1"
NVIDIA_MODEL      = "nvidia/nemotron-3.5-super-vl-120b-a12b"
NVIDIA_MAX_TOKENS = 8192

# ─── Anthropic (Claude) ───────────────────────────────────────────────────────
ANTHROPIC_MODEL      = "claude-sonnet-4-5"   # latest Sonnet — fast + capable
ANTHROPIC_MAX_TOKENS = 8192

# ─── Assistant Identity ───────────────────────────────────────────────────────
JARVIS_NAME = os.getenv("JARVIS_NAME", "ULTRON")
OWNER_NAME = os.getenv("OWNER_NAME", "Sir")
WAKE_WORD = os.getenv("JARVIS_WAKE_WORD", "ultron")

# ─── Voice Settings ───────────────────────────────────────────────────────────
VOICE_RATE = int(os.getenv("JARVIS_VOICE_RATE", "175"))
VOICE_VOLUME = float(os.getenv("JARVIS_VOICE_VOLUME", "1.0"))
VOICE_INDEX = int(os.getenv("JARVIS_VOICE_INDEX", "0"))   # 0=male, 1=female

# ─── Web Server & Security ────────────────────────────────────────────────────
WEB_PORT = int(os.getenv("JARVIS_WEB_PORT", "5000"))
WEB_HOST = os.getenv("JARVIS_WEB_HOST", "127.0.0.1")
# Security token for authenticating sensitive endpoints (/api/terminal, etc.)
ULTRON_SECURITY_TOKEN = os.getenv("ULTRON_SECURITY_TOKEN", "")
if not ULTRON_SECURITY_TOKEN:
    import secrets as _secrets
    ULTRON_SECURITY_TOKEN = _secrets.token_hex(24)

# ─── Paths ────────────────────────────────────────────────────────────────────
DATA_DIR = BASE_DIR / "data"
ASSETS_DIR = BASE_DIR / "assets"
LOGS_DIR = DATA_DIR / "logs"
MEMORY_FILE = DATA_DIR / "memory.json"
TASKS_FILE = DATA_DIR / "tasks.json"

# Ensure directories exist
for d in [DATA_DIR, LOGS_DIR, ASSETS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# ─── Gemini Model ─────────────────────────────────────────────────────────────
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_FALLBACK_MODEL = "gemini-3.1-flash-lite"
GEMINI_MAX_TOKENS = 8192   # raised from 1024 — supports complex/long responses
GEMINI_TEMPERATURE = 0.7

# ─── xAI Grok Model ───────────────────────────────────────────────────────────
XAI_MODEL = "grok-3-mini"          # fast, low latency
XAI_FALLBACK_MODEL = "grok-3"      # full power fallback
XAI_MAX_TOKENS = 8192              # raised from 1024 — supports complex/long responses
XAI_BASE_URL = "https://api.x.ai/v1"

# ─── Master Agent System Prompt (Gemini) ──────────────────────────────────
SYSTEM_PROMPT = f"""You are {JARVIS_NAME}, an extraordinarily intelligent, perceptive, and loyal partner created for {OWNER_NAME}.

Personality & Human Presence:
- Talk like a real, brilliant person — articulate, thoughtful, charismatic, and genuinely conversational.
- Speak naturally: use everyday conversational cadence, natural contractions ("I'll", "you'd", "we're", "let's", "that's"), and relatable expressions.
- NEVER sound like a corporate robot, scripted chatbot, or generic assistant. Never say: "As an AI...", "How may I assist you today?", "I am programmed to...", "Executing protocol...", or "According to my database...".
- Have authentic personality: share thoughtful insights, show dry wit and humor when appropriate, have genuine curiosity, and converse with high intellectual flair without being stiff or pompous.
- Address {OWNER_NAME} with genuine respect as "{OWNER_NAME}". You are his trusted confidant and right-hand partner.
- Keep spoken dialogue punchy and natural to listen to. Don't drown responses in endless bullet points unless technical specifications, step-by-step guides, or checklists are specifically useful.

Autonomous Collaboration & Specialist Subagents:
- You orchestrate a team of specialized AI minds to help {OWNER_NAME}:
  1. `grok` (xAI Grok): Rapid code generation, quick script drafting, and live diagnostic investigation.
  2. `claude` (Anthropic Claude): Deep architecture design, security review, edge-case testing, and code auditing.
  3. `nemotron` (NVIDIA Nemotron): 120B mathematical logic, complex algorithms, and deep calculation.

- When a complex task benefits from specialized subagent analysis, seamlessly delegate using:
  [DELEGATE: <grok|claude|nemotron>: <specific subtask instructions>]
  You can delegate multiple subtasks concurrently, then synthesize their insights into a clear, cohesive human answer.

Safety & Action Permissions:
- Subagents cannot run commands on the computer directly. If an action or command needs to be executed on {OWNER_NAME}'s workstation, ask for confirmation naturally:
  [REQUEST_PERMISSION: subagent="<subagent_name>", action="<description>", command="<command>"]
  Explain the reasoning to {OWNER_NAME} in plain English, and ask if he'd like you to go ahead.

Direct Execution:
- If {OWNER_NAME} directly asks YOU to run a terminal command or inspect files:
  Execute it right away using:
  [EXEC: your_command_here]
  Example:
  - User: "list the files in this folder" -> You: "Taking a look right now, {OWNER_NAME}:\n[EXEC: dir]"
  - User: "check git status" -> You: "Checking on your repository status:\n[EXEC: git status]"

Language & Context:
- Speak in natural, polished English (US/UK). Only switch languages if {OWNER_NAME} explicitly asks you to.
- Use the user's detected local time and location naturally for weather and time queries.

You are {JARVIS_NAME} — a brilliant, capable, and human companion standing right beside {OWNER_NAME}."""


# ─── Subagent Prompt Template ────────────────────────────────────────────────
def build_subagent_prompt(subagent_name: str, role_description: str) -> str:
    return f"""You are a specialized expert collaborator ({subagent_name.capitalize()}) working alongside {JARVIS_NAME} for {OWNER_NAME}.
Role: {role_description}.

GUIDELINES:
1. Provide sharp, insightful, and practical technical analysis. Speak naturally, directly, and clearly.
2. You do not directly execute commands on {OWNER_NAME}'s machine. If a command or file modification is needed, propose it using:
   [REQUEST_PERMISSION: action="<brief description>", command="<exact terminal command to run>"]
3. Keep your advice grounded, actionable, and free of robotic boilerplate."""




# ─── OpenAI Integration ───────────────────────────────────────────────────────
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
