"""
JARVIS Web Server — Flask + SocketIO web interface backend
"""

import re
import threading
from flask import Flask, render_template, request, jsonify, make_response
from flask_cors import CORS
from flask_socketio import SocketIO, emit

from core.config import WEB_HOST, WEB_PORT, JARVIS_NAME, OWNER_NAME, ULTRON_SECURITY_TOKEN
from core.identity import get_user_profile, get_active_user_name
from core.audit import get_audit_logger
from core.settings import get_settings_manager, get_integrations_status
from core.brain import JarvisBrain
from core.intent_parser import IntentParser
from core.dispatcher import Dispatcher
from core.logger import log


def to_speech(text: str) -> str:
    """
    Convert a formatted display response into a clean, natural spoken sentence.
    Strips markdown, emoji, tables, code blocks, bullet lists, and technical noise.
    Returns only the first meaningful spoken portion (max ~2 sentences) so Ultron
    sounds like he's *talking*, not reading a report.
    """
    if not text:
        return ""

    # 1. Remove fenced code blocks entirely
    text = re.sub(r'```[\s\S]*?```', '', text)

    # 2. Remove inline code
    text = re.sub(r'`[^`]+`', '', text)

    # 2b. Strip HTML tags (including permission cards)
    text = re.sub(r'<[^>]+>', ' ', text)

    # 3. Strip markdown links — keep label only
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)

    # 4. Strip bold / italic markers
    text = re.sub(r'\*{1,3}([^*]+)\*{1,3}', r'\1', text)

    # 5. Strip markdown headings (#, ##, ###)
    text = re.sub(r'#{1,6}\s+', '', text)

    # 6. Strip all emoji (Unicode ranges)
    text = re.sub(
        r'[\U00002600-\U000027BF]|[\U0001F300-\U0001FAFF]|'
        r'[\U00002702-\U000027B0]|[\U0000FE00-\U0000FE0F]|'
        r'[\U0001F1E0-\U0001F1FF]|[\u2600-\u26FF]|[\u2700-\u27BF]|'
        r'[\u23E9-\u23F3]|[\u23F8-\u23FA]|[\u25AA-\u25AB]|'
        r'[\u25B6]|[\u25C0]|[\u25FB-\u25FE]|[\u2614-\u2615]|'
        r'[\u2648-\u2653]|[\u267F]|[\u2693]|[\u26A1]|[\u26AA-\u26AB]|'
        r'[\u26BD-\u26BE]|[\u26C4-\u26C5]|[\u26CE]|[\u26D4]|'
        r'[\u26EA]|[\u26F2-\u26F3]|[\u26F5]|[\u26FA]|[\u26FD]|'
        r'[\u2702]|[\u2705]|[\u2708-\u270D]|[\u270F]|[\u2712]|'
        r'[\u2714]|[\u2716]|[\u271D]|[\u2721]|[\u2728]|[\u2733-\u2734]|'
        r'[\u2744]|[\u2747]|[\u274C]|[\u274E]|[\u2753-\u2755]|'
        r'[\u2757]|[\u2763-\u2764]|[\u2795-\u2797]|[\u27A1]|[\u27B0]|'
        r'[\u27BF]|[\u2934-\u2935]|[\u2B05-\u2B07]|[\u2B1B-\u2B1C]|'
        r'[\u2B50]|[\u2B55]|[\u3030]|[\u303D]|[\u3297]|[\u3299]|'
        r'[\U0001F004]|[\U0001F0CF]|[\U0001F170-\U0001F171]|'
        r'[\U0001F17E-\U0001F17F]|[\U0001F18E]|[\U0001F191-\U0001F19A]|'
        r'[\U0001F1E0-\U0001F1FF]|✓|✅|⚠|⚡|🔴|🟢|🔵|🟡|•|·',
        '', text
    )

    # 7. Strip lines that look like table rows, status lines, or raw data
    lines = text.split('\n')
    spoken_lines = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        # Skip pure table rows (|...|...|)
        if re.match(r'^\|.+\|', line):
            continue
        # Skip lines that are mostly dashes (table separators)
        if re.match(r'^[-=|+\s]{3,}$', line):
            continue
        # Skip lines that look like "Key: value" system telemetry (short label: data)
        if re.match(r'^[A-Za-z ]{2,25}:\s+[\d.]+', line) and len(line) < 60:
            continue
        # Skip bullet-list lines (-, *, •)
        if re.match(r'^[-*•]\s+', line):
            # Extract the content after the bullet
            content = re.sub(r'^[-*•]\s+', '', line).strip()
            if content:
                spoken_lines.append(content)
            continue
        spoken_lines.append(line)

    text = ' '.join(spoken_lines)

    # 8. Collapse multiple spaces/newlines
    text = re.sub(r'\s{2,}', ' ', text).strip()

    # 9. Remove residual special chars (except common punctuation)
    text = re.sub(r'[^\w\s.,!?;:\'"()\-]', '', text)

    # 10. Trim to ~400 chars so TTS stays conversational, not a wall of text
    if len(text) > 400:
        # Cut at last sentence boundary before 400 chars
        cut = text[:400]
        last_period = max(cut.rfind('.'), cut.rfind('!'), cut.rfind('?'))
        if last_period > 100:
            text = cut[:last_period + 1]
        else:
            text = cut.rsplit(' ', 1)[0] + '.'

    return text.strip()

# Global references (set by main.py)
_brain: JarvisBrain = None
_dispatcher: Dispatcher = None
_voice = None

from pathlib import Path
_WEB_DIR = Path(__file__).resolve().parent.parent / "web"
app = Flask(
    __name__,
    template_folder=str(_WEB_DIR / "templates"),
    static_folder=str(_WEB_DIR / "static")
)
app.config["SECRET_KEY"] = ULTRON_SECURITY_TOKEN
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

# ─── CORS & WebSocket Protection ──────────────────────────────────────────────
# Permitted local origin domains
_ALLOWED_ORIGINS = [
    f"http://127.0.0.1:{WEB_PORT}",
    f"http://localhost:{WEB_PORT}",
    f"http://{WEB_HOST}:{WEB_PORT}",
]
CORS(app, origins=_ALLOWED_ORIGINS, supports_credentials=True)
socketio = SocketIO(
    app,
    cors_allowed_origins=_ALLOWED_ORIGINS,
    async_mode="threading",
    max_http_buffer_size=25 * 1024 * 1024,
)


@app.after_request
def add_no_cache_headers(response):
    """Prevent stale HUD HTML/JS/CSS caching across PWA and Edge app launches."""
    if response.mimetype in ("text/html", "application/javascript", "text/css"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


def init_web(brain: JarvisBrain, dispatcher: Dispatcher, voice=None):
    """Initialize the web server with JARVIS components and wire proactive scheduler."""
    global _brain, _dispatcher, _voice
    _brain = brain
    _dispatcher = dispatcher
    _voice = voice

    if dispatcher and hasattr(dispatcher, "proactive"):
        def _emit_proactive(alert_payload: dict):
            msg = alert_payload.get("message", "")
            spoken = to_speech(msg)
            target = _active_sid
            if target:
                socketio.emit("proactive_alert", {"message": msg, "spoken": spoken, "type": alert_payload.get("type", "routine")}, to=target)
            else:
                socketio.emit("proactive_alert", {"message": msg, "spoken": spoken, "type": alert_payload.get("type", "routine")})
        dispatcher.proactive.on_alert = _emit_proactive
        dispatcher.proactive.start_scheduler(poll_seconds=300)


def is_request_authorized() -> bool:
    """
    Verify that an incoming request possesses a valid security token
    or an authentic session cookie. Protects against external unauthorized access and CSRF.
    """
    auth_header = request.headers.get("X-Ultron-Token") or request.headers.get("Authorization")
    if auth_header:
        token = auth_header.replace("Bearer ", "").strip()
        if token == ULTRON_SECURITY_TOKEN:
            return True

    if request.cookies.get("ultron_session") == ULTRON_SECURITY_TOKEN:
        return True

    return False


@app.route("/")
def index():
    """Serve the main web interface with session authorization and active email identity."""
    profile = get_user_profile().to_dict()
    resp = make_response(render_template(
        "index.html",
        jarvis_name=JARVIS_NAME,
        owner_name=profile["name"],
        user_email=profile["email"],
        security_token=ULTRON_SECURITY_TOKEN
    ))
    resp.set_cookie("ultron_session", ULTRON_SECURITY_TOKEN, httponly=True, samesite="Lax")
    return resp


@app.route("/signalhouse")
def signalhouse():
    """Serve the SIGNALHOUSE single-screen hero prototype."""
    return render_template("signalhouse.html")


@app.route("/api/chat", methods=["POST"])
def chat():
    """HTTP endpoint for chat (non-WebSocket)."""
    data = request.get_json(silent=True) or {}
    raw_msg = data.get("message", "")
    user_input = (raw_msg if isinstance(raw_msg, str) else str(raw_msg or "")).strip()
    files = data.get("files") if isinstance(data.get("files"), list) else []

    if not user_input and not files:
        return jsonify({"error": "Empty message"}), 400

    try:
        if not user_input and files:
            user_input = "Please inspect and summarize the attached file(s)."
        intent = IntentParser.parse(user_input)
        response = _dispatcher.dispatch(intent, files=files)
        return jsonify({
            "response": response,
            "intent": intent.action,
        })
    except Exception as e:
        log.error("Web chat error: %s", str(e))
        return jsonify({"error": str(e)}), 500


@app.route("/api/status")
def status():
    """Return Ultron system status, active email identity, and metrics."""
    from skills.system_skills import SystemSkills
    profile = get_user_profile().to_dict()
    metrics = SystemSkills.get_system_metrics()
    return jsonify({
        "online": True,
        "phase": 5,
        "name": JARVIS_NAME,
        "owner": profile["name"],
        "email": profile["email"],
        "model": "Gemini Brain + NVIDIA Nemotron Worker",
        "metrics": metrics,
        # keep 'system' string for backward compat with chat skill
        "system": SystemSkills.get_system_info(),
    })


@app.route("/api/profile", methods=["GET", "POST"])
def user_profile():
    """Get or update the active user email (updates how Ultron addresses the user)."""
    prof = get_user_profile()
    if request.method == "POST":
        if not is_request_authorized():
            return jsonify({"error": "Unauthorized"}), 403
        data = request.get_json(silent=True) or {}
        email = (data.get("email") or "").strip()
        display_name = (data.get("name") or "").strip() or None
        if not email:
            prof.clear_email()
            return jsonify({"ok": True, "profile": prof.to_dict()})
        ok, res = prof.set_email(email, display_name=display_name)
        if not ok:
            return jsonify({"ok": False, "error": res}), 400
        get_audit_logger().record("profile_updated", f"Active email set to {email}", stage="observe")
        return jsonify({"ok": True, "profile": prof.to_dict()})
    return jsonify({"ok": True, "profile": prof.to_dict()})


@app.route("/api/stop", methods=["POST"])
def api_stop():
    """Kill switch endpoint: immediately halts TTS and active brain work."""
    if not is_request_authorized():
        return jsonify({"error": "Unauthorized"}), 403
    if _voice:
        _voice.stop_speaking()
    msg = _brain.trigger_stop("Web HUD Kill Switch") if _brain else "Stopped."
    socketio.emit("stopped", {"message": msg})
    return jsonify({"ok": True, "message": msg})


@app.route("/api/audit")
def api_audit():
    """Return recent agent-loop and action audit entries."""
    try:
        limit = min(int(request.args.get("limit", 25)), 100)
    except ValueError:
        limit = 25
    return jsonify({"entries": get_audit_logger().recent(limit)})


@app.route("/api/memory", methods=["GET", "POST", "DELETE"])
def api_memory():
    """Query, store, or forget Phase 2 SQLite long-term memories."""
    ltm = _brain.memory_store.long_term
    if request.method == "GET":
        query = (request.args.get("q") or "").strip()
        category = (request.args.get("category") or "").strip().lower() or None
        if query:
            items = ltm.search(query, limit=10, category=category)
        else:
            items = ltm.list_memories(category=category, limit=50)
        return jsonify({"ok": True, "memories": items, "stats": ltm.stats()})

    if not is_request_authorized():
        return jsonify({"error": "Unauthorized"}), 403

    data = request.get_json(silent=True) or {}
    if request.method == "POST":
        content = (data.get("content") or "").strip()
        category = (data.get("category") or "").strip().lower() or None
        if not content:
            return jsonify({"ok": False, "error": "Memory content is required."}), 400
        item = _brain.remember(content, category=category)
        return jsonify({"ok": True, "memory": item, "stats": ltm.stats()})

    # DELETE: forget by id or semantic query
    target = (data.get("id") or data.get("query") or "").strip() if not isinstance(data.get("id"), int) else str(data.get("id"))
    if not target:
        return jsonify({"ok": False, "error": "Provide 'id' or 'query' to forget."}), 400
    deleted = _brain.forget(target)
    return jsonify({"ok": True, "deleted": deleted, "stats": ltm.stats()})


@app.route("/api/tools", methods=["GET", "POST"])
def api_tools():
    """List typed Phase 3 tool schemas or execute a tool via ToolRegistry."""
    if request.method == "GET":
        return jsonify({"ok": True, "tools": _dispatcher.registry.list_schemas()})

    if not is_request_authorized():
        return jsonify({"error": "Unauthorized"}), 403

    data = request.get_json(silent=True) or {}
    name = (data.get("tool") or data.get("name") or "").strip()
    args = data.get("args") if isinstance(data.get("args"), dict) else {}
    confirmed = bool(data.get("confirmed", False))
    res = _dispatcher.registry.execute(name, args=args, confirmed=confirmed)
    return jsonify(res), (200 if res.get("ok") or res.get("requires_confirmation") else 400)


@app.route("/api/permissions", methods=["GET", "POST", "DELETE"])
def api_permissions():
    """View, grant, or revoke least-privilege local folder access."""
    from skills.system_skills import SystemSkills
    if request.method == "GET":
        return jsonify({"ok": True, "allowed_folders": SystemSkills.list_allowed_folders()})

    if not is_request_authorized():
        return jsonify({"error": "Unauthorized"}), 403

    data = request.get_json(silent=True) or {}
    folder = (data.get("folder") or "").strip()
    if request.method == "POST":
        ok, msg = SystemSkills.allow_folder(folder)
        return jsonify({"ok": ok, "message": msg, "allowed_folders": SystemSkills.list_allowed_folders()}), (200 if ok else 400)

    msg = SystemSkills.revoke_folder(folder)
    return jsonify({"ok": True, "message": msg, "allowed_folders": SystemSkills.list_allowed_folders()})


@app.route("/api/briefing", methods=["GET", "POST"])
def api_briefing():
    """Generate a Morning Briefing or update briefing news topics."""
    if request.method == "POST":
        if not is_request_authorized():
            return jsonify({"error": "Unauthorized"}), 403
        data = request.get_json(silent=True) or {}
        topics = data.get("topics")
        if isinstance(topics, list):
            saved = _dispatcher.proactive.set_topics(topics)
            return jsonify({"ok": True, "topics": saved})
        return jsonify({"ok": False, "error": "Provide 'topics' list."}), 400

    use_llm = request.args.get("raw", "").lower() not in ("1", "true")
    briefing = _dispatcher.proactive.build_morning_briefing(use_llm=use_llm)
    return jsonify({"ok": True, "briefing": briefing, "topics": _dispatcher.proactive.get_topics()})


@app.route("/api/proactive", methods=["GET", "POST"])
def api_proactive():
    """Fetch proactive routine/task alerts or update proactive preferences."""
    if request.method == "POST":
        if not is_request_authorized():
            return jsonify({"error": "Unauthorized"}), 403
        data = request.get_json(silent=True) or {}
        updated = _dispatcher.proactive.update_settings(data)
        return jsonify({"ok": True, "settings": updated})

    alerts = _dispatcher.proactive.check_routine_alerts()
    return jsonify({"ok": True, "alerts": alerts, "settings": _dispatcher.proactive.settings})


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    """Phase 5 settings API for voice, personality, proactive preferences, and integrations."""
    mgr = get_settings_manager()
    if request.method == "POST":
        if not is_request_authorized():
            return jsonify({"error": "Unauthorized"}), 403
        data = request.get_json(silent=True) or {}
        updated = mgr.update(data)
        if isinstance(data.get("proactive"), dict) and _dispatcher and hasattr(_dispatcher, "proactive"):
            _dispatcher.proactive.update_settings(data["proactive"])
        get_audit_logger().record("settings_updated", "Updated Ultron settings via HUD", stage="observe")
        return jsonify({
            "ok": True,
            "settings": updated,
            "proactive": _dispatcher.proactive.settings if _dispatcher and hasattr(_dispatcher, "proactive") else {},
            "integrations": get_integrations_status(),
        })

    return jsonify({
        "ok": True,
        "settings": mgr.to_dict(),
        "profile": get_user_profile().to_dict(),
        "proactive": _dispatcher.proactive.settings if _dispatcher and hasattr(_dispatcher, "proactive") else {},
        "integrations": get_integrations_status(),
    })


@app.route("/api/dashboard")
def api_dashboard():
    """Aggregated Phase 5 dashboard snapshot: status, recent actions, memory, permissions, integrations."""
    from skills.system_skills import SystemSkills
    profile = get_user_profile().to_dict()
    metrics = SystemSkills.get_system_metrics()
    ltm = _brain.memory_store.long_term if _brain else None
    proactive = _dispatcher.proactive if (_dispatcher and hasattr(_dispatcher, "proactive")) else None

    return jsonify({
        "ok": True,
        "status": {
            "online": True,
            "name": JARVIS_NAME,
            "owner": profile["name"],
            "email": profile["email"],
            "kill_switch": _brain.kill_switch.is_triggered() if (_brain and hasattr(_brain, "kill_switch")) else False,
            "pending_permission": bool(_brain and _brain.pending_permission),
            "metrics": metrics,
        },
        "recent_actions": get_audit_logger().recent(20),
        "memory": {
            "stats": ltm.stats() if ltm else {},
            "items": ltm.list_memories(limit=25) if ltm else [],
        },
        "permissions": {
            "allowed_folders": SystemSkills.list_allowed_folders(),
        },
        "proactive": {
            "alerts": proactive.check_routine_alerts(mark_fired=False) if proactive else [],
            "settings": proactive.settings if proactive else {},
            "topics": proactive.get_topics() if proactive else [],
        },
        "integrations": get_integrations_status(),
        "settings": get_settings_manager().to_dict(),
    })


@app.route("/api/history")
def history():
    """Return conversation history."""
    return jsonify({"history": _brain.get_history()})


@app.route("/api/tasks")
def tasks():
    """Return task list."""
    return jsonify({"tasks": _dispatcher.tasks.tasks})


@app.route("/api/terminal", methods=["POST"])
def terminal():
    """Execute a shell command and return structured output (Requires Authorization)."""
    if not is_request_authorized():
        log.warning("Blocked unauthorized access attempt to /api/terminal from %s", request.remote_addr)
        return jsonify({"error": "Unauthorized: Missing or invalid security token."}), 403

    data = request.get_json() or {}
    command = (data.get("command") or "").strip()
    cwd = data.get("cwd", None)

    if not command:
        return jsonify({"error": "No command provided"}), 400

    from skills.system_skills import SystemSkills
    result = SystemSkills.run_terminal_command(command, cwd=cwd)
    return jsonify(result)


@app.route("/api/location", methods=["GET", "POST"])
def location():
    """Return or update the user's detected location via IP or GPS geolocation."""
    from skills.web_skills import WebSkills
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        lat = data.get("lat")
        lon = data.get("lon")
        city = data.get("city")
        if lat is not None and lon is not None:
            res = WebSkills.update_gps_location(float(lat), float(lon))
            return jsonify(res)
        elif city:
            res = WebSkills.set_custom_location(str(city))
            return jsonify({"ok": True, "message": res, "location": WebSkills.get_location()})
    loc = WebSkills.get_location()
    return jsonify(loc)


@app.route("/api/screenshot", methods=["GET", "POST"])
def screenshot_endpoint():
    """Trigger or upload a screenshot."""
    from skills.system_skills import SystemSkills
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        image_b64 = data.get("image")
        if image_b64:
            # Client provided base64 screenshot from browser
            import base64
            try:
                if "," in image_b64:
                    image_b64 = image_b64.split(",", 1)[1]
                raw_bytes = base64.b64decode(image_b64)
                web_screenshots_dir = Path(__file__).resolve().parent.parent / "web" / "static" / "screenshots"
                web_screenshots_dir.mkdir(parents=True, exist_ok=True)
                latest_path = web_screenshots_dir / "latest.png"
                with open(latest_path, "wb") as f:
                    f.write(raw_bytes)
                return jsonify({"ok": True, "url": "/static/screenshots/latest.png"})
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 400

    result = SystemSkills.take_screenshot()
    return jsonify({"result": result, "url": "/static/screenshots/latest.png"})


@app.route("/api/apps")
def list_apps():
    """Return the full installed app catalog (UWP + Win32 Start Menu apps)."""
    from skills.system_skills import SystemSkills
    catalog = SystemSkills.get_app_catalog()
    return jsonify({"apps": catalog, "count": len(catalog)})


@app.route("/api/apps/refresh")
def refresh_apps():
    """Force rebuild of the installed app catalog."""
    from skills.system_skills import SystemSkills
    SystemSkills._catalog_built = False
    catalog = SystemSkills.get_app_catalog()
    return jsonify({"ok": True, "apps": catalog, "count": len(catalog)})








# ─── Active session tracking ──────────────────────────────────────────────────
_active_sid = None

@socketio.on("connect")
def on_connect():
    global _active_sid
    _active_sid = request.sid
    log.info("WebSocket client connected: %s", _active_sid)
    emit("status", {"connected": True, "name": JARVIS_NAME})


@socketio.on("disconnect")
def on_disconnect():
    log.info("WebSocket client disconnected")


@socketio.on("stop")
def on_stop():
    """Immediate WebSocket kill switch."""
    if _voice:
        _voice.stop_speaking()
    msg = _brain.trigger_stop("WebSocket Kill Switch") if _brain else "Stopped."
    emit("stopped", {"message": msg})
    emit("thinking", {"status": False})


@socketio.on("message")
def on_message(data):
    """Handle real-time chat messages via WebSocket."""
    global _active_sid
    data = data if isinstance(data, dict) else {}
    raw_msg = data.get("message", "")
    user_input = (raw_msg if isinstance(raw_msg, str) else str(raw_msg or "")).strip()
    files = data.get("files") if isinstance(data.get("files"), list) else []
    if not user_input and not files:
        return

    log.info("WebSocket message: %s (attachments: %d)", user_input, len(files))
    sid = request.sid
    _active_sid = sid  # update to latest
    emit("thinking", {"status": True})

    def process():
        response = None
        intent_action = "chat"
        try:
            prompt_text = user_input
            if not prompt_text and files:
                prompt_text = "Please inspect and summarize the attached file(s)."
            intent = IntentParser.parse(prompt_text)
            intent_action = intent.action
            response = _dispatcher.dispatch(intent, files=files)
        except Exception as e:
            log.error("WebSocket dispatch error: %s", str(e))
            response = f"I encountered an error, {get_active_user_name()}: {str(e)}"
        finally:
            if response is None:
                response = f"My apologies, {get_active_user_name()}. That request didn't complete. Please try again."
            # spoken = clean natural TTS version; message = full formatted display text
            spoken = to_speech(response)
            target = _active_sid or sid
            if target:
                socketio.emit("response", {"message": response, "spoken": spoken, "intent": intent_action}, to=target)
                socketio.emit("thinking", {"status": False}, to=target)
            else:
                socketio.emit("response", {"message": response, "spoken": spoken, "intent": intent_action})
                socketio.emit("thinking", {"status": False})


    socketio.start_background_task(process)


def run_web(debug: bool = False):
    """Start the Flask-SocketIO web server."""
    from core.config import WEB_HOST as current_host, WEB_PORT as current_port
    log.info("Starting web server at http://%s:%d", current_host, current_port)
    socketio.run(
        app,
        host=current_host,
        port=current_port,
        debug=debug,
        use_reloader=False,
        log_output=False,
        allow_unsafe_werkzeug=True
    )
