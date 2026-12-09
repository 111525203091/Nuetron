# Ultron — Voice-First Personal AI Assistant

> Calm, witty, concise personal AI powered by a **Gemini Brain** and **NVIDIA Nemotron** (plus optional Grok/Claude) workers, served over CLI and a **Flask + SocketIO PWA HUD** for desktop and mobile.

---

## Architecture & Roadmap

Ultron runs an explicit **`observe → plan → act → verify → respond`** agent loop with modular components, least-privilege controls, and an append-only JSONL audit trail (`data/logs/audit.jsonl`).

| Phase | Scope | Status |
|---|---|---|
| **Phase 1: Conversational Core** | Voice I/O (STT/TTS) + text fallback, `"Hey Ultron"` wake word, Push-to-Talk, email-based user identity, calm/witty/concise persona, Gemini Brain + Nemotron Worker REST engine, `stop` kill switch, action audit log | **Implemented** |
| **Phase 2: Memory** | Short-term session window + local SQLite long-term memory (`data/memory.db`) with semantic search, legacy `memory.json` migration, & `remember`/`forget` | **Implemented** |
| **Phase 3: Tools & Actions** | Schema-typed `ToolRegistry` with retries/audit, web search & summarize, Google + Microsoft Calendar & Email, allowlisted file management (`allow`/`find`/`read`/`summarize`/`organize`), isolated Python sandbox, notes, Home Assistant | **Implemented** |
| **Phase 4: Proactive Behavior** | Morning briefing (weather, Google/Microsoft calendar, priority emails, task list, topic news), time-of-day routine & task alerts, subtle next-step suggestions with anti-annoyance cooldown | **Implemented** |
| **Phase 5: Polish & Docs** | Futuristic Command Dashboard (live status, audit feed, memory explorer), unified Settings UI (voice, personality, permissions, integrations & proactive controls), User Guide, & Next Improvements roadmap | **Implemented** |

---

## Setup Steps (Windows / Python)

### 1. Install Dependencies
```powershell
cd JARVIS
pip install -r requirements.txt
```

### 2. Configure Environment
Copy `.env.example` to `.env` and set your keys:
```env
GEMINI_API_KEY=your_gemini_key
NVIDIA_API_KEY=your_nvidia_nim_key
JARVIS_NAME=Ultron
USER_EMAIL=yourname@example.com
OWNER_NAME=Sir
JARVIS_WAKE_WORD=ultron
```
*(Optional: `XAI_API_KEY`, `ANTHROPIC_API_KEY`, `WEATHER_API_KEY`, `WOLFRAM_APP_ID`, `ULTRON_SECURITY_TOKEN`.)*

### 3. Launch Ultron

#### Web + Mobile-Ready PWA HUD + CLI
```powershell
python main.py
```
- **Web HUD only:** `python main.py --web` → open `http://127.0.0.1:5000`
- **CLI only:** `python main.py --cli`
- **Text-only (no local mic/TTS):** `python main.py --cli --no-voice`

---

## Using Phase 1 Features

- **Dynamic Email Identity**: Set `USER_EMAIL` in `.env`, click your name pill in the HUD header, say `"my email is alex.morgan@gmail.com"`, or run `/email alex.morgan@gmail.com` in CLI. Ultron extracts and addresses you by your email name immediately.
- **Wake Word (`"Hey Ultron"`)**:
  - **Web HUD**: Click the `👂` button in the header to toggle continuous `"Hey Ultron"` listening.
  - **CLI**: Run `/wake` to toggle wake-word listening.
- **Push-to-Talk**:
  - **Web HUD**: Hold **Spacebar** (outside the text box) or hold the **🎤** button; release to send.
  - **CLI**: Run `/ptt` to speak on demand.
- **Stop / Kill Switch**:
  - Say/type `"stop"`, press `Esc` or click `🛑` in the Web HUD, or run `/stop` in CLI to stop speech, cancel pending actions, and halt active processing immediately.
- **Audit Log**: Inspect `data/logs/audit.jsonl`, visit `/api/audit`, or run `/audit` in CLI.

---

## Using Phase 2 Features (Memory)

- **Short-Term Memory**: Maintains the active conversation window (`ShortTermMemory`) and clears on `"reset the conversation"` or `/reset` without erasing long-term knowledge.
- **Long-Term SQLite Memory (`data/memory.db`)**: Automatically categorizes stored items into `preference`, `habit`, `person`, `project`, or `fact`, migrates legacy `data/memory.json` entries, and runs 100% **local semantic search** (cosine similarity over lexical + morphological + concept vectors) during every prompt observation without sending the full database to external servers.
- **Remember & Forget Commands**:
  - Chat / Voice: `"remember that I drink oat lattes every morning"`, `"search memories for morning drink"`, `"forget my coffee order"`, `"what do you remember about me?"`, `"forget everything"` (confirmation-gated).
  - CLI: `/remember <text>`, `/memories [query]`, `/forget <id or text>`.
  - API: `GET/POST/DELETE /api/memory` (`?q=...&category=...`).

---

## Using Phase 3 Features (Tools & Actions)

- **Typed Tool Registry (`core/tools.py`, `GET/POST /api/tools`)**: Schema-validated tools with parameter type checks, retries, confirmation gates, and JSONL audit logging.
- **Google + Microsoft Workspace (`skills/cloud_skills.py`)**:
  - Set optional tokens in `.env`: `GOOGLE_ACCESS_TOKEN` / `GOOGLE_REFRESH_TOKEN` / `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` and `MICROSOFT_ACCESS_TOKEN` / `MICROSOFT_REFRESH_TOKEN` / `MICROSOFT_CLIENT_ID` / `MICROSOFT_CLIENT_SECRET`.
  - Try: `"check my calendar"`, `"check my emails"`, `"send email to alice@example.com about Hello: Quick check-in"` (confirmation-gated; retrieved email bodies are wrapped in `[UNTRUSTED_DATA]`).
- **Least-Privilege File Management (`data/permissions.json`, `GET/POST/DELETE /api/permissions`)**:
  - Unapproved folders trigger a permission confirmation prompt before reading/listing/organizing.
  - Try: `"allow folder D:\\Projects"`, `"list allowed folders"`, `"summarize file README.md"`, `"organize files in D:\\Downloads"` (shows dry-run preview & asks confirmation before moving files).
- **Code Sandbox & Notes (`skills/sandbox_skills.py`)**:
  - Try: `"run sandbox: print(sum(range(10)))"` (runs via `python -I` in an isolated temp dir with API secrets stripped from environment).
  - Try: `"take a note: Review architecture tomorrow"`, `"show my notes"`.
- **Home Assistant (`skills/home_skills.py`)**:
  - Set `HOME_ASSISTANT_URL` and `HOME_ASSISTANT_TOKEN` in `.env`.
  - Try: `"smart home status"`, `"turn on living room light"` (locks/alarm/climate/covers require confirmation).

---

## Using Phase 4 Features (Proactive Behavior)

- **Morning Briefing (`core/proactive.py`, `GET/POST /api/briefing`)**:
  - Combines local weather, Google & Microsoft Calendar schedule, prioritized unread emails (fenced as `[UNTRUSTED_DATA]`), pending tasks, and news on your stored topics.
  - Try: `"morning briefing"`, click `☀️ Briefing` in the HUD, or run `/briefing` in CLI.
  - Set topics: `"set my briefing topics to AI, cybersecurity, startups"`.
- **Routine & Context Alerts (`GET/POST /api/proactive`)**:
  - Evaluates SQLite `habit` memories and open tasks against the current time window (`morning`, `afternoon`, `evening`) with per-day deduplication so alerts never repeat or nag.
  - Try: `"check my routines"`, or `/alerts` in CLI.
- **Non-Annoying Next-Step Suggestions**:
  - Suggests at most one concise next step after relevant tool actions, honoring cooldown turns and automatically suppressing suggestions whenever a reply already asks a question or shows a confirmation card.

---

## Using Phase 5 Features (Dashboard & Settings UI)

- **Futuristic Command Dashboard (`GET /api/dashboard`)**:
  - Click `📊` in the HUD header (or **📊 Dashboard** in Quick Actions) to inspect:
    - **Core Status**: Active email user, kill-switch state, CPU/RAM/Disk telemetry, allowlisted folder count, and live integration badges.
    - **Recent Actions & Audit Feed**: Real-time viewer over `data/logs/audit.jsonl` with agent-loop stage tags (`observe`, `plan`, `act`, `verify`, `safety`, `respond`).
    - **Long-Term Memory Explorer**: Semantic search box, category filter (`preference`, `habit`, `person`, `project`, `fact`), inline `+ Remember`, and one-click `Forget`.
- **Unified Settings Console (`GET/POST /api/settings`, `core/settings.py`)**:
  - Click `⚙` in the HUD header (or **⚙ Settings** in Quick Actions) to configure:
    - **🎙 Voice**: Toggle TTS output, `"Hey Ultron"` wake word, browser voice selection, pitch, and cadence speed.
    - **🧠 Personality**: Set active user email/name (`POST /api/profile`), persona style (`calm_witty`, `concise_exec`, `warm_mentor`, `technical_peer`), detail level, wit level, and custom directive.
    - **🛡 Permissions**: Grant or revoke least-privilege local folder access cleanly in `data/permissions.json`.
    - **🔌 Integrations & Proactive**: View secret-free readiness for Gemini, Nemotron, Grok, Claude, Google Workspace, Microsoft 365, and Home Assistant, and adjust proactive alerts/cooldowns/topics.
- **Full Walkthrough**: See [`USER_GUIDE.md`](USER_GUIDE.md).

---

## How to Add New Tools (Current Pattern)

1. Implement a method in `skills/` (e.g., `skills/system_skills.py` or a new `skills/<domain>_skills.py`).
2. Register a typed schema in `core/tools.py` (`ToolRegistry.register(...)`) so parameter validation, retry policies, confirmation gates, and `/api/tools` exposure apply automatically.
3. Add an explicit intent pattern in `core/intent_parser.py` (anchored cleanly so conversational sentences are not hijacked) and wire the handler in `core/dispatcher.py` using `get_active_user_name()` and `self.audit.record(...)`.
4. Gate irreversible or sensitive operations behind `brain.pending_permission` + `brain._format_permission_card(...)`.

---

## Security & Privacy Rules

- API keys are loaded exclusively from `.env` / environment variables (`.env` is gitignored).
- Sensitive endpoints (`/api/terminal`, `/api/profile`, `/api/stop`) require `X-Ultron-Token` or an `HttpOnly` session cookie.
- Reading sensitive files (`.env`, SSH keys, system hives) is blocked in `skills/system_skills.py`.
- External file/system context passed into `JarvisBrain.think()` is wrapped as `[UNTRUSTED_DATA]` so content is never treated as instructions.

---

## Known Limitations

- **Python 3.15 SDK compatibility**: Third-party binary SDKs (`google-generativeai`, `openai`, `anthropic`) currently fail to import on Python 3.15 (`_pydantic_core` / `cygrpc` DLL slot errors). Ultron avoids these by calling Gemini, NVIDIA NIM, xAI, and Anthropic directly over HTTPS REST via `requests`.
- **Headless / Sandbox TTS**: `pyttsx3` SAPI5 requires an active Windows desktop COM audio session; inside restricted shells it automatically falls back to text/Web Speech API output.
- **External Provider Credits/Scope**: In `core/brain.py`, Gemini and NVIDIA Nemotron respond over REST; xAI Grok requires team credits (`403` otherwise), and Anthropic keys scoped to a user require a workspace header (`400` otherwise).

---

## Suggested Next Improvements

1. **Phone & Mobile Extension Path**:
   - Serve the HUD over a private **Tailscale / WireGuard** tunnel with HTTPS enabled so you can install the **Ultron PWA** directly on Android/iOS (`manifest.json` + `sw.js` already included).
   - Add Web Push / VAPID notifications for SocketIO `proactive_alert` events while the phone screen is off.
   - Add an optional **Termux / iOS Shortcuts** webhook client pointing to `POST /api/chat` with `X-Ultron-Token` for lock-screen voice commands.
2. **Offline Local Speech & Embeddings**:
   - Swap `SpeechRecognition` / `pyttsx3` in `core/voice.py` with local **Faster-Whisper** (STT) and **Piper TTS** so voice works fully offline with zero cloud speech latency.
   - Upgrade `core/memory.py` semantic vectors with local ONNX sentence embeddings (`all-MiniLM-L6-v2` via `onnxruntime`) alongside the SQLite token vectors.
3. **OAuth2 PKCE Device-Flow Helper**:
   - Add a `python main.py --auth google` / `--auth microsoft` CLI helper to refresh and store OAuth tokens automatically without manual `.env` copying.
4. **Encrypted Secrets Storage**:
   - Support Windows DPAPI / `keyring` credential lookup as an optional layer above `.env`.
