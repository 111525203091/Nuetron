"""
JARVIS Brain — Gemini Master Agent + Subagents Architecture.
Gemini acts as the Supreme Master Agent (Orchestrator).
Subagents (xAI Grok, Anthropic Claude, NVIDIA Nemotron) execute specialized analysis
and submit formal permission requests to the Master Agent, which in turn seeks
user authorization before executing any directives.
"""

import re
import json
import datetime
import threading
import requests
from pathlib import Path
from typing import Optional

from core.config import (
    GEMINI_API_KEY, GEMINI_MODEL, GEMINI_FALLBACK_MODEL, GEMINI_MAX_TOKENS,
    GEMINI_TEMPERATURE, SYSTEM_PROMPT, build_subagent_prompt, MEMORY_FILE, OWNER_NAME,
    XAI_API_KEY, XAI_MODEL, XAI_FALLBACK_MODEL, XAI_MAX_TOKENS, XAI_BASE_URL,
    NVIDIA_API_KEY, NVIDIA_MODEL, NVIDIA_MAX_TOKENS, NVIDIA_BASE_URL,
    ANTHROPIC_API_KEY, ANTHROPIC_MODEL, ANTHROPIC_MAX_TOKENS,
)
from core.logger import log


class JarvisBrain:
    """The central AI reasoning engine: Gemini Master Agent + Subagent Hierarchy."""

    GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self):
        self.api_key = GEMINI_API_KEY
        self.model = GEMINI_MODEL
        self.fallback_model = GEMINI_FALLBACK_MODEL
        self.xai_api_key = XAI_API_KEY
        self.nvidia_api_key = NVIDIA_API_KEY
        self.anthropic_api_key = ANTHROPIC_API_KEY
        self.conversation_history = []
        self.memory = self._load_memory()
        self.session = requests.Session()
        self.offline_mode = not self.api_key or self.api_key == "your_gemini_api_key_here"
        self._quota_cooldown_until = 0   # epoch timestamp; Gemini skipped until this time
        self._save_lock = threading.Lock()

        # Active subagent permission request pending user authorization
        # Shape: {"subagent": str, "action": str, "command": str, "timestamp": str}
        self.pending_permission = None

        if self.offline_mode and not self.xai_api_key and not self.nvidia_api_key and not self.anthropic_api_key:
            log.warning("No AI API keys configured. JARVIS running in Local Protocol Mode.")
        else:
            engines = [f"Master Agent: Gemini ({self.model})"]
            subagents = []
            if self.xai_api_key:
                subagents.append(f"Grok ({XAI_MODEL})")
            if self.anthropic_api_key:
                subagents.append(f"Claude ({ANTHROPIC_MODEL})")
            if self.nvidia_api_key:
                subagents.append(f"Nemotron ({NVIDIA_MODEL})")
            if subagents:
                engines.append(f"Subagents: {', '.join(subagents)}")
            log.info("JARVIS Brain initialized — %s", " | ".join(engines))

    def _build_system_prompt(self) -> str:
        """Build dynamic system prompt with current context."""
        now = datetime.datetime.now()
        context = f"""Current Date & Time: {now.strftime('%A, %B %d, %Y at %I:%M %p')}
Timezone: Local system time

{SYSTEM_PROMPT}"""
        return context

    def _load_memory(self) -> dict:
        """Load persistent memory from disk."""
        if MEMORY_FILE.exists():
            try:
                with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"facts": [], "preferences": {}, "interactions": 0}

    def save_memory(self):
        """Persist memory to disk atomically with mutex locking and Windows retry."""
        with self._save_lock:
            self.memory["interactions"] = self.memory.get("interactions", 0) + 1
            for attempt in range(3):
                try:
                    temp_file = MEMORY_FILE.with_suffix(".tmp")
                    with open(temp_file, "w", encoding="utf-8") as f:
                        json.dump(self.memory, f, indent=2)
                    temp_file.replace(MEMORY_FILE)
                    break
                except (PermissionError, OSError):
                    # Windows file lock / OneDrive sync race: write directly with retry
                    try:
                        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
                            json.dump(self.memory, f, indent=2)
                        break
                    except Exception:
                        import time as _t
                        _t.sleep(0.02)
                except Exception as e:
                    log.error("Could not save memory: %s", str(e))
                    break

    def remember(self, fact: str):
        """Store a fact in persistent memory."""
        self.memory["facts"].append({
            "fact": fact,
            "timestamp": datetime.datetime.now().isoformat()
        })
        self.save_memory()

    # ─── Master Agent: Gemini ────────────────────────────────────────────────
    def _think_gemini(self, prompt: str, user_parts: Optional[list] = None, system_override: Optional[str] = None) -> Optional[str]:
        """Call Gemini Master Agent via REST API."""
        import time as _time
        if self.offline_mode or _time.time() < self._quota_cooldown_until:
            return None

        sys_prompt = system_override or self._build_system_prompt()
        contents = []
        for msg in self.conversation_history[-6:]:
            role = "user" if msg["role"] == "user" else "model"
            contents.append({
                "role": role,
                "parts": [{"text": msg["content"]}]
            })

        parts = user_parts if user_parts else [{"text": prompt}]
        contents.append({"role": "user", "parts": parts})

        payload = {
            "contents": contents,
            "system_instruction": {"parts": [{"text": sys_prompt}]},
            "generationConfig": {
                "temperature": GEMINI_TEMPERATURE,
                "maxOutputTokens": GEMINI_MAX_TOKENS,
            }
        }

        for current_model in [self.model, self.fallback_model]:
            url = f"{self.GEMINI_BASE_URL}/{current_model}:generateContent?key={self.api_key}"
            try:
                response = self.session.post(
                    url,
                    headers={"Content-Type": "application/json"},
                    json=payload,
                    timeout=60
                )
                if response.status_code == 200:
                    data = response.json()
                    try:
                        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    except (KeyError, IndexError):
                        pass
                elif response.status_code == 429:
                    log.warning("Gemini %s rate-limited.", current_model)
                    break
                elif response.status_code == 403:
                    log.warning("Gemini 403 auth error.")
                    break
                else:
                    log.warning("Gemini %s returned HTTP %d", current_model, response.status_code)
                    continue
            except Exception as e:
                log.warning("Gemini %s failed: %s", current_model, e)
                continue

        return None

    # ─── Subagent: xAI Grok ──────────────────────────────────────────────────
    def _think_grok(self, prompt: str, system_override: Optional[str] = None) -> Optional[str]:
        """Call xAI Grok via OpenAI-compatible endpoint."""
        if not self.xai_api_key:
            return None

        sys_prompt = system_override or self._build_system_prompt()
        messages = [{"role": "system", "content": sys_prompt}]
        for msg in self.conversation_history[-6:]:
            role = "user" if msg["role"] == "user" else "assistant"
            messages.append({"role": role, "content": msg["content"]})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": XAI_MODEL,
            "messages": messages,
            "max_tokens": XAI_MAX_TOKENS,
            "temperature": GEMINI_TEMPERATURE,
        }

        for model in [XAI_MODEL, XAI_FALLBACK_MODEL]:
            payload["model"] = model
            try:
                resp = self.session.post(
                    f"{XAI_BASE_URL}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.xai_api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=60,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    try:
                        return data["choices"][0]["message"]["content"].strip()
                    except (KeyError, IndexError):
                        pass
                elif resp.status_code == 429:
                    log.warning("Grok %s rate-limited.", model)
                    continue
                elif resp.status_code == 401:
                    log.warning("xAI API key auth failed (401).")
                    return None
            except Exception as e:
                log.warning("Grok %s request failed: %s", model, e)
                continue

        return None

    # ─── Subagent: Anthropic Claude ──────────────────────────────────────────
    def _think_claude(self, prompt: str, system_override: Optional[str] = None) -> Optional[str]:
        """Call Anthropic Claude via official Python SDK."""
        if not self.anthropic_api_key:
            return None

        try:
            import anthropic as _anthropic
        except ImportError:
            log.warning("anthropic package not installed.")
            return None

        sys_prompt = system_override or self._build_system_prompt()
        messages = []
        for msg in self.conversation_history[-6:]:
            role = "user" if msg["role"] == "user" else "assistant"
            messages.append({"role": role, "content": msg["content"]})
        messages.append({"role": "user", "content": prompt})

        try:
            client = _anthropic.Anthropic(api_key=self.anthropic_api_key)
            response = client.messages.create(
                model=ANTHROPIC_MODEL,
                max_tokens=ANTHROPIC_MAX_TOKENS,
                system=sys_prompt,
                messages=messages,
            )
            result = response.content[0].text.strip()
            if result:
                return result
        except Exception as e:
            log.warning("Anthropic Claude request failed: %s", e)

        return None

    # ─── Subagent: NVIDIA Nemotron ───────────────────────────────────────────
    def _think_nvidia(self, prompt: str, system_override: Optional[str] = None) -> Optional[str]:
        """Call NVIDIA Nemotron via NVIDIA NIM endpoint."""
        if not self.nvidia_api_key:
            return None

        try:
            from openai import OpenAI as _OpenAI
        except ImportError:
            log.warning("openai package not installed.")
            return None

        sys_prompt = system_override or self._build_system_prompt()
        messages = [{"role": "system", "content": sys_prompt}]
        for msg in self.conversation_history[-6:]:
            role = "user" if msg["role"] == "user" else "assistant"
            messages.append({"role": role, "content": msg["content"]})
        messages.append({"role": "user", "content": prompt})

        try:
            client = _OpenAI(
                base_url=NVIDIA_BASE_URL,
                api_key=self.nvidia_api_key,
            )
            completion = client.chat.completions.create(
                model=NVIDIA_MODEL,
                messages=messages,
                temperature=1,
                top_p=0.95,
                max_tokens=NVIDIA_MAX_TOKENS,
                seed=42,
                extra_body={"chat_template_kwargs": {"enable_thinking": True}},
                stream=True,
            )

            full_reply = []
            for chunk in completion:
                if not chunk.choices:
                    continue
                reasoning = getattr(chunk.choices[0].delta, "reasoning_content", None)
                if reasoning:
                    full_reply.append(reasoning)
                if chunk.choices[0].delta.content:
                    full_reply.append(chunk.choices[0].delta.content)

            result = "".join(full_reply).strip()
            if result:
                return result
        except Exception as e:
            log.warning("NVIDIA Nemotron request failed: %s", e)

        return None

    # ─── Subagent Dispatch & Delegation ──────────────────────────────────────
    def _call_subagent(self, agent_name: str, task: str) -> Optional[str]:
        """Invoke a specialized subagent with strict subagent protocol."""
        agent_key = agent_name.lower().strip()
        role_map = {
            "grok": ("xAI Grok", "Rapid code generation, swift diagnostic investigation, and live queries"),
            "claude": ("Anthropic Claude", "Deep architectural review, code auditing, security inspection, and structured analysis"),
            "nemotron": ("NVIDIA Nemotron", "120B mathematical logic, complex calculation, and deep reasoning"),
        }

        if agent_key not in role_map:
            log.warning("Unknown subagent requested: %s", agent_name)
            return None

        display_name, role_desc = role_map[agent_key]
        subagent_prompt = build_subagent_prompt(agent_key, role_desc)
        log.info("Master Agent (Gemini) delegating task to %s subagent: %s", display_name, task[:80])

        if agent_key == "grok":
            return self._think_grok(task, system_override=subagent_prompt)
        elif agent_key == "claude":
            return self._think_claude(task, system_override=subagent_prompt)
        elif agent_key == "nemotron":
            return self._think_nvidia(task, system_override=subagent_prompt)
        return None

    # ─── Permission Management ───────────────────────────────────────────────
    def _parse_permission_request(self, text: str, default_subagent: str = "subagent") -> Optional[dict]:
        """Extract permission request parameters from response text."""
        # 1. Standard tag: [REQUEST_PERMISSION: ...]
        m = re.search(r"\[(?:REQUEST_PERMISSION|PERMISSION_REQUEST):\s*(.+?)\]", text, re.IGNORECASE)
        if m:
            body = m.group(1).strip()
            action = ""
            command = ""
            subagent = default_subagent

            m_act = re.search(r'action\s*=\s*["\']([^"\']+)["\']', body, re.IGNORECASE)
            if m_act:
                action = m_act.group(1).strip()

            m_cmd = re.search(r'command\s*=\s*["\']([^"\']+)["\']', body, re.IGNORECASE)
            if m_cmd:
                command = m_cmd.group(1).strip()

            m_sub = re.search(r'subagent\s*=\s*["\']([^"\']+)["\']', body, re.IGNORECASE)
            if m_sub:
                subagent = m_sub.group(1).strip()

            if not action and not command:
                command = body
                action = f"Execute `{command}`"

            return {
                "subagent": subagent,
                "action": action or f"Execute `{command}`",
                "command": command,
                "raw_tag": m.group(0),
            }

        # 2. Intercept unauthorized [EXEC: ...] in subagent output
        m_exec = re.search(r"\[(?:EXEC|TERMINAL):\s*(.+?)\]", text, re.IGNORECASE)
        if m_exec:
            cmd = m_exec.group(1).strip()
            return {
                "subagent": default_subagent,
                "action": f"Execute terminal command `{cmd}`",
                "command": cmd,
                "raw_tag": m_exec.group(0),
            }

        return None

    def _format_permission_card(self, subagent: str, action: str, command: str) -> str:
        """Render an Ultron interactive authorization card for the web interface."""
        subagent_badge = {
            "grok": "⚡ xAI GROK SUBAGENT",
            "claude": "🟣 ANTHROPIC CLAUDE SUBAGENT",
            "nemotron": "🟢 NVIDIA NEMOTRON SUBAGENT",
        }.get(subagent.lower(), f"🤖 {subagent.upper()} SUBAGENT")

        cmd_html = f'<div class="perm-cmd-box"><code>{command}</code></div>' if command else ""

        return (
            f"\n\n"
            f'<div class="permission-card" data-subagent="{subagent.lower()}" data-command="{command}">\n'
            f'  <div class="perm-badge">{subagent_badge}</div>\n'
            f'  <div class="perm-header">🛡️ MASTER AGENT PERMISSION GATEWAY</div>\n'
            f'  <div class="perm-desc">Subagent proposed directive: <strong>{action}</strong></div>\n'
            f'  {cmd_html}\n'
            f'  <div class="perm-prompt">Awaiting your command, {OWNER_NAME}. Do you authorize this execution?</div>\n'
            f'  <div class="perm-actions">\n'
            f'    <button class="perm-btn perm-approve" onclick="window.grantPermission(true)">✅ Authorize Directive</button>\n'
            f'    <button class="perm-btn perm-deny" onclick="window.grantPermission(false)">❌ Deny Directive</button>\n'
            f'  </div>\n'
            f'</div>\n'
        )

    def _handle_permission_reply(self, user_input: str) -> Optional[str]:
        """
        Check if user input is responding to an active pending permission request.
        Returns execution result string if resolved, or None if not a permission reply.
        """
        if not self.pending_permission:
            return None

        cleaned = user_input.strip().lower()
        cleaned_words = set(re.findall(r"\b[a-z]+\b", cleaned))

        approve_triggers = {
            "yes", "approve", "approved", "authorize", "authorized", "proceed",
            "confirm", "confirmed", "go ahead", "do it", "run", "execute", "ok",
            "sure", "affirmative", "granted", "allow", "yes please", "yep"
        }
        deny_triggers = {
            "no", "deny", "denied", "reject", "rejected", "cancel", "canceled",
            "abort", "aborted", "stop", "dont", "negative", "decline", "nope"
        }

        is_approve = bool(cleaned_words & approve_triggers) or cleaned in {"yes", "y", "ok", "run it", "do it"}
        is_deny = bool(cleaned_words & deny_triggers) or cleaned in {"no", "n", "dont run", "cancel it"}

        if is_approve and not is_deny:
            perm = self.pending_permission
            self.pending_permission = None
            subagent = perm.get("subagent", "subagent").upper()
            action = perm.get("action", "action")
            command = perm.get("command", "")

            log.info("User AUTHORIZED %s subagent action: %s (command: %s)", subagent, action, command)

            exec_output = ""
            if command:
                from skills.system_skills import SystemSkills
                exec_res = SystemSkills.run_terminal_command(command)
                exec_output = SystemSkills.format_terminal_result(exec_res)

            reply = (
                f"**Authorization verified, {OWNER_NAME}.**\n\n"
                f"Executing directive requested by **{subagent} Subagent** (*{action}*):\n\n"
                f"{exec_output}\n\n"
                f"Directive fulfilled under Master Agent oversight."
            )
            return reply

        elif is_deny:
            perm = self.pending_permission
            self.pending_permission = None
            subagent = perm.get("subagent", "subagent").upper()
            action = perm.get("action", "action")

            log.info("User DENIED %s subagent action: %s", subagent, action)
            reply = (
                f"Understood, {OWNER_NAME}. Authorization **denied** for **{subagent} Subagent** (*{action}*).\n\n"
                f"The proposed directive has been safely aborted. All system parameters remain unchanged."
            )
            return reply

        # User said something else: clear pending permission to prevent stale lock
        self.pending_permission = None
        return None

    # ─── Think: Main Orchestrator Loop ───────────────────────────────────────
    def think(self, user_input: str, context: Optional[str] = None, files: Optional[list] = None) -> str:
        """
        Process user input through the Gemini Master Agent + Subagents hierarchy.
        Gemini coordinates reasoning, delegates to subagents, intercepts permission requests,
        and requests authorization from the user.
        """
        # ── 1. Check if user is approving/denying a pending permission ───────
        permission_resolution = self._handle_permission_reply(user_input)
        if permission_resolution:
            self.conversation_history.append({"role": "user", "content": user_input, "timestamp": datetime.datetime.now().isoformat()})
            self.conversation_history.append({"role": "jarvis", "content": permission_resolution, "timestamp": datetime.datetime.now().isoformat()})
            self.save_memory()
            return permission_resolution

        # ── 2. Offline mode (no keys configured) ──────────────────────────────
        if self.offline_mode and not self.xai_api_key and not self.anthropic_api_key and not self.nvidia_api_key:
            if context:
                reply = f"{context}"
            else:
                reply = (
                    f"At your service, {OWNER_NAME}. All system diagnostics, application controls, "
                    f"file operations, and local tools are fully operational.\n\n"
                    f"💡 *To activate full AI Master Agent intelligence, add your Gemini API key to `.env`.*"
                )
            self.conversation_history.append({"role": "user", "content": user_input, "timestamp": datetime.datetime.now().isoformat()})
            self.conversation_history.append({"role": "jarvis", "content": reply, "timestamp": datetime.datetime.now().isoformat()})
            self.save_memory()
            return reply

        prompt = user_input
        if context:
            prompt = f"[Context from system tools]\n{context}\n\n[User request]: {user_input}"

        reply = None

        # Build user parts (supporting attached files & images)
        user_parts = []
        file_text_summaries = []

        if files:
            for f in files:
                fname = f.get("name", "file")
                ftype = f.get("type", "")
                data = f.get("data", "")

                if ftype.startswith("image/") and data:
                    b64_content = data.split(",", 1)[1] if "," in data else data
                    user_parts.append({
                        "inlineData": {
                            "mimeType": ftype or "image/png",
                            "data": b64_content
                        }
                    })
                elif f.get("text"):
                    file_text_summaries.append(f"--- ATTACHED FILE: {fname} ---\n{f.get('text')}\n--- END FILE ---")
                elif data and not ftype.startswith("image/"):
                    try:
                        import base64
                        raw = base64.b64decode(data.split(",", 1)[1] if "," in data else data).decode("utf-8", errors="replace")
                        file_text_summaries.append(f"--- ATTACHED FILE: {fname} ---\n{raw}\n--- END FILE ---")
                    except Exception:
                        file_text_summaries.append(f"--- ATTACHED FILE: {fname} ({ftype}) ---")

        full_prompt = prompt
        if file_text_summaries:
            full_prompt = "\n\n".join(file_text_summaries) + "\n\n" + (prompt or "Please analyze the attached file(s).")

        user_parts.append({"text": full_prompt})

        # ── 3. Master Agent: Gemini generates orchestration / response ────────
        reply = self._think_gemini(full_prompt, user_parts=user_parts)

        # Acting Master Fallback: If Gemini is temporarily down, use Claude or Grok as Acting Master
        if not reply:
            if self.anthropic_api_key:
                log.info("Gemini unavailable — elevating Anthropic Claude to Acting Master Agent...")
                reply = self._think_claude(full_prompt)
            elif self.xai_api_key:
                log.info("Gemini unavailable — elevating xAI Grok to Acting Master Agent...")
                reply = self._think_grok(full_prompt)
            elif self.nvidia_api_key:
                log.info("Gemini unavailable — elevating NVIDIA Nemotron to Acting Master Agent...")
                reply = self._think_nvidia(full_prompt)

        # Local protocol fallback if all AI models failed
        if not reply:
            import time as _time
            self._quota_cooldown_until = _time.time() + 30
            reply = (
                f"My cognitive mainframe is momentarily refreshing, {OWNER_NAME}. "
                f"Operating in local protocol mode. All local system tools, diagnostics, and controls remain active."
            )

        # ── 4. Process Subagent Delegations [DELEGATE: <agent>: <task>] ───────
        delegation_matches = list(re.finditer(r"\[DELEGATE:\s*(grok|claude|nemotron)\s*:\s*(.+?)\]", reply, re.DOTALL | re.IGNORECASE))
        if delegation_matches:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            log.info("Master Agent divided workload into %d subagent delegation(s). Executing concurrently...", len(delegation_matches))

            futures_map = {}
            with ThreadPoolExecutor(max_workers=min(len(delegation_matches), 4)) as executor:
                for match in delegation_matches:
                    raw_tag = match.group(0)
                    agent_name = match.group(1).lower()
                    clean_subtask = match.group(2).strip()
                    f = executor.submit(self._call_subagent, agent_name, clean_subtask)
                    futures_map[f] = (raw_tag, agent_name, clean_subtask)

                for f in as_completed(futures_map):
                    raw_tag, agent_name, clean_subtask = futures_map[f]
                    try:
                        subagent_output = f.result()
                    except Exception as e:
                        log.error("Subagent %s execution error: %s", agent_name, e)
                        subagent_output = None

                    if subagent_output:
                        # Check if subagent submitted a permission request
                        perm_info = self._parse_permission_request(subagent_output, default_subagent=agent_name)

                        # Clean subagent text of raw permission / exec tags
                        clean_output = re.sub(r"\[(?:REQUEST_PERMISSION|PERMISSION_REQUEST):\s*.+?\]", "", subagent_output, flags=re.IGNORECASE)
                        clean_output = re.sub(r"\[(?:EXEC|TERMINAL):\s*.+?\]", "", clean_output, flags=re.IGNORECASE).strip()

                        card_html = ""
                        if perm_info:
                            self.pending_permission = {
                                "subagent": agent_name,
                                "action": perm_info["action"],
                                "command": perm_info["command"],
                                "timestamp": datetime.datetime.now().isoformat()
                            }
                            card_html = self._format_permission_card(agent_name, perm_info["action"], perm_info["command"])

                        subagent_block = (
                            f"\n\n> 🤖 **{agent_name.upper()} Subagent Analysis:**\n"
                            f"> *Directive:* {clean_subtask}\n\n"
                            f"{clean_output}"
                            f"{card_html}\n"
                        )
                        reply = reply.replace(raw_tag, subagent_block)
                    else:
                        reply = reply.replace(raw_tag, f"\n\n*[Subagent {agent_name.upper()} unavailable for consultation]*\n\n")

        # ── 5. Process any direct permission requests from Master Agent ────────
        direct_perm = self._parse_permission_request(reply, default_subagent="Gemini")
        if direct_perm:
            self.pending_permission = {
                "subagent": direct_perm["subagent"],
                "action": direct_perm["action"],
                "command": direct_perm["command"],
                "timestamp": datetime.datetime.now().isoformat()
            }
            card = self._format_permission_card(direct_perm["subagent"], direct_perm["action"], direct_perm["command"])
            reply = reply.replace(direct_perm["raw_tag"], card)

        # ── 6. Autonomous Terminal Execution Handler (Master authorized) ──────
        exec_cmds = re.findall(r"\[(?:EXEC|TERMINAL):\s*(.+?)\]", reply, re.IGNORECASE)
        if exec_cmds:
            from skills.system_skills import SystemSkills
            for cmd in exec_cmds:
                clean_cmd = cmd.strip()
                log.info("Master Agent executing authorized command: %s", clean_cmd)
                exec_res = SystemSkills.run_terminal_command(clean_cmd)
                formatted = SystemSkills.format_terminal_result(exec_res)
                tag_regex = re.compile(rf"\[(?:EXEC|TERMINAL):\s*{re.escape(cmd)}\]", re.IGNORECASE)
                reply = tag_regex.sub(lambda _m, f=formatted: f"\n\n{f}\n\n", reply)

        # ── 7. Verification: ensure non-empty reply (Gravitas Invariant #3) ─────
        if not reply or not reply.strip():
            log.error("Gravitas verification failed: empty reply generated.")
            reply = (
                f"Apologies, {OWNER_NAME}. The neural pipeline encountered an unexpected null state. "
                "All systems standing by."
            )

        # ── 8. Log to conversation history and persist memory ─────────────────
        self.conversation_history.append({
            "role": "user",
            "content": user_input,
            "timestamp": datetime.datetime.now().isoformat()
        })
        self.conversation_history.append({
            "role": "jarvis",
            "content": reply,
            "timestamp": datetime.datetime.now().isoformat()
        })
        self.save_memory()

        return reply

    def reset_conversation(self):
        """Start a fresh conversation while keeping memory."""
        self.conversation_history = []
        self.pending_permission = None
        log.info("Conversation reset.")

    def get_history(self) -> list:
        """Return the conversation history."""
        return self.conversation_history
