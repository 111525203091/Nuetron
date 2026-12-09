# Ultron User Guide

A quick, practical reference for running and talking to **Ultron** on Windows, desktop HUD, and mobile PWA.

---

## 1. Starting Ultron

From inside the `JARVIS/` directory:

```powershell
# Interactive HUD + CLI (default)
python main.py

# Web HUD only -> open http://127.0.0.1:5000
python main.py --web

# CLI only
python main.py --cli
```

Your greeting name is derived automatically from whichever email is active (`USER_EMAIL` in `.env`, the top-right name pill in the HUD, `"my email is ..."`, or `/email you@domain.com` in CLI).

---

## 2. Voice, Wake Word & Kill Switch

- **Wake Word (`"Hey Ultron"`)**: Toggle the `👂` button in the HUD header (or `/wake` in CLI). Say `"Hey Ultron, what's on my schedule today?"`.
- **Push-to-Talk**: Hold **Spacebar** (outside text boxes) or hold the **🎤** button, speak, and release to send. In CLI, use `/ptt`.
- **Stop / Kill Switch**: Say/type `"stop"`, press **Esc**, click **🛑**, or run `/stop` in CLI to stop speech output, cancel pending confirmations, and pause active work immediately.

---

## 3. Memory (Short-Term & Long-Term)

- **Teach Ultron**: `"remember that my standup is at 9:30 AM"`, or `/remember ...` in CLI, or use `+ Remember` inside the **📊 Dashboard**.
- **Search Memories**: `"what do you remember about coffee?"`, or search semantically inside **📊 Dashboard -> Long-Term Memory**.
- **Forget**: `"forget my coffee order"` or click **Forget** beside any memory in the Dashboard. Wipe all requires explicit confirmation (`"forget everything"`).
- **Reset Chat Window**: `"reset the conversation"` or `/reset` clears short-term context while preserving long-term SQLite memory.

---

## 4. Tools, Files, Cloud & Smart Home

- **Files (Least Privilege)**: Unapproved local folders ask permission first via a confirmation card. Manage folders anytime in **⚙ Settings -> Permissions** or via `"allow folder <path>"`, `"list allowed folders"`, `"summarize file <path>"`, `"organize files in <folder>"`. Sensitive files (`.env`, SSH keys) are always blocked.
- **Google + Microsoft Workspace**: Configure optional OAuth env vars in `.env`, then ask `"check my calendar"`, `"check my emails"`, or `"send email to ..."`. Outgoing emails always require confirmation.
- **Home Assistant**: Set `HOME_ASSISTANT_URL` and `HOME_ASSISTANT_TOKEN` in `.env`, then ask `"smart home status"` or `"turn on office light"`. Locks, alarms, covers, and climate changes ask confirmation first.
- **Python Sandbox & Notes**: `"run sandbox: print(2**10)"`, `"take a note: ..."`, `"show my notes"`.

---

## 5. Morning Briefings & Proactive Alerts

- **Morning Briefing**: Click **☀️ Briefing**, say `"morning briefing"`, or run `/briefing` for weather, calendar, prioritized emails, pending tasks, and news on your saved topics.
- **Customize Topics**: `"set my briefing topics to AI, cybersecurity, startups"` or update them in **⚙ Settings -> Integrations**.
- **Routine Check**: `"check my routines"` or `/alerts` shows pending habits/tasks matched to the time of day without repeating already-fired alerts on the same day.

---

## 6. Command Dashboard & Settings Console

- **📊 Command Dashboard**: Opens a live cockpit displaying Core Status, CPU/RAM/Disk telemetry, connected integrations, Recent Actions from `data/logs/audit.jsonl`, and an interactive Long-Term Memory Explorer.
- **⚙ Settings Console**:
  - **Voice**: TTS toggle, wake word toggle, voice model, pitch, and speed.
  - **Personality**: User email identity, persona tone, response detail level, wit level, and custom preference directive.
  - **Permissions**: View, grant, or revoke local folders in `data/permissions.json`.
  - **Integrations**: Live connection status (no secrets displayed) + proactive alert preferences.

---

## 7. Extending Ultron to Your Phone

Ultron already ships with a mobile-responsive PWA (`web/static/manifest.json` and `sw.js`). To reach it safely from your phone:
1. Join your PC and phone on a private encrypted mesh VPN such as **Tailscale** or **WireGuard** (do not expose port `5000` publicly to the internet).
2. Open the Tailscale HTTPS URL in mobile Chrome or Safari and tap **Add to Home Screen** to install Ultron as a standalone phone app.
3. For quick mobile shortcuts (iOS Shortcuts / Android Tasker), send authenticated HTTPS requests to `/api/chat` with the `X-Ultron-Token` header.
