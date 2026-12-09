/* ════════════════════════════════════════
   JARVIS Web App — JavaScript
   ════════════════════════════════════════ */

'use strict';

// ─── Security Token Helper ────────────────────────────────────
function getUltronToken() {
  const meta = document.querySelector('meta[name="ultron-token"]');
  return meta ? meta.getAttribute('content') : '';
}

function getMetaValue(name, fallback = '') {
  const meta = document.querySelector(`meta[name="${name}"]`);
  return meta ? (meta.getAttribute('content') || fallback) : fallback;
}

// ─── State ────────────────────────────────────────────────────
const state = {
  socket: null,
  isThinking: false,
  voiceOutputEnabled: true,
  voiceInputActive: false,
  wakeWordEnabled: false,
  pttActive: false,
  recognition: null,
  wakeRecognition: null,
  theme: 'dark',
  msgHistory: [],
  pendingFiles: [],
  ownerName: getMetaValue('ultron-owner', 'Sir'),
  userEmail: getMetaValue('ultron-email', ''),
};

// ─── DOM Refs ─────────────────────────────────────────────────
const $ = (id) => document.getElementById(id);
const chatMessages = $('chat-messages');
const userInput    = $('user-input');
const sendBtn      = $('send-btn');
const micBtn       = $('mic-btn');
const thinkingEl   = $('thinking');
const connDot      = $('conn-dot');
const connStatus   = $('conn-status');
const toastEl      = $('toast');
const clockEl      = $('clock');

// ─── Init ─────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  initSocket();
  initVoice();
  initParticles();
  initClock();
  initSystemStats();
  initQuickActions();
  initControls();
  initInputHandlers();
  initPWA();
  initTerminal();
  initLocation();
  initPlasmaRingOrb();
  initDashboard();
  initSettingsModal();
  restoreChatHistory();

  // Speak greeting after voices load (delay to ensure SpeechSynthesis is ready)
  setTimeout(() => {
    const hour = new Date().getHours();
    const greet = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
    const who = state.ownerName || 'Sir';
    const lines = [
      `${greet}, ${who}! Good to see you. What are we diving into today?`,
      `${greet}, ${who}! Ready whenever you are. What's on your mind?`,
      `Hey, ${greet.toLowerCase()}, ${who}. Hope your day is going great. How can I help?`,
    ];
    speakText(lines[Math.floor(Math.random() * lines.length)]);
  }, 1500);
});

// ─── Plasma Ring Voice Orb ────────────────────────────────────
let plasmaOrb = null;
let plasmaHeaderOrb = null;

function initPlasmaRingOrb() {
  if (typeof PlasmaRingController !== 'function') return;

  // 1. Main Welcome/Stage Plasma Orb (260px container, radius ~130 to fit)
  const container = $('plasma-orb-main');
  if (container) {
    plasmaOrb = new PlasmaRingController('plasma-orb-main', {
      colors: ['#FF1744', '#0055FF', '#FF0055', '#7928CA', '#00E5FF'],
      density: 80,
      speed: 75,
      waveHeight: 18,
      centerOpacity: 85,
      scale: 36,
      dragSensitivity: 100,
      tilt: 20,
      radius: 130
    });
  }

  // 2. Header Persistent Plasma Orb (48px container, radius ~20 to fit)
  const headerContainer = $('plasma-header-orb');
  if (headerContainer) {
    plasmaHeaderOrb = new PlasmaRingController('plasma-header-orb', {
      colors: ['#FF1744', '#0055FF', '#FF0055', '#7928CA', '#00E5FF'],
      density: 40,
      speed: 80,
      waveHeight: 10,
      centerOpacity: 90,
      scale: 36,
      dragSensitivity: 50,
      tilt: 20,
      radius: 20
    });
  }
}

function broadcastVoiceToPlasma(active, intensity = 1.0) {
  if (plasmaOrb) plasmaOrb.setVoiceActivity(active, intensity);
  if (plasmaHeaderOrb) plasmaHeaderOrb.setVoiceActivity(active, intensity);
}

// ─── Chat Persistence ─────────────────────────────────────────
function saveChatHistory() {
  try {
    const messages = [];
    chatMessages.querySelectorAll('.msg').forEach(el => {
      const role = el.classList.contains('jarvis') ? 'jarvis' : 'user';
      const bubble = el.querySelector('.msg-bubble');
      if (bubble) messages.push({ role, html: bubble.innerHTML });
    });
    // Keep last 30 messages only
    const trimmed = messages.slice(-30);
    localStorage.setItem('ultron_chat_history', JSON.stringify(trimmed));
  } catch(e) {}
}

function restoreChatHistory() {
  try {
    const saved = localStorage.getItem('ultron_chat_history');
    if (!saved) return;
    const messages = JSON.parse(saved);
    if (!messages || !messages.length) return;
    const welcome = chatMessages.querySelector('.welcome-msg');
    if (welcome) welcome.style.display = 'none';
    messages.forEach(({ role, html }) => {
      const now = new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' });
      const isJarvis = role === 'jarvis';
      const msgEl = document.createElement('div');
      msgEl.className = `msg ${role}`;
      msgEl.innerHTML = `
        <div class="msg-avatar">${isJarvis ? 'U' : '⬡'}</div>
        <div class="msg-content">
          <div class="msg-meta">${isJarvis ? 'ULTRON' : 'YOU'} · ${now}</div>
          <div class="msg-bubble">${html}</div>
        </div>
      `;
      chatMessages.appendChild(msgEl);
    });
    chatMessages.scrollTop = chatMessages.scrollHeight;
  } catch(e) {}
}

// ─── Socket.IO ────────────────────────────────────────────────
function initSocket() {
  state.socket = io();

  state.socket.on('connect', () => {
    connDot.className = 'status-dot online';
    connStatus.textContent = 'ONLINE';
    showToast('Connected to ULTRON');
  });

  state.socket.on('disconnect', () => {
    connDot.className = 'status-dot';
    connStatus.textContent = 'OFFLINE';
    showToast('Connection lost — attempting to reconnect...', 'warn');
  });

  state.socket.on('status', (data) => {
    if (data.connected) {
      connDot.className = 'status-dot online';
      connStatus.textContent = 'ONLINE';
    }
  });

  state.socket.on('thinking', (data) => {
    setThinking(data.status);
  });

  state.socket.on('response', (data) => {
    setThinking(false);
    appendMessage('jarvis', data.message);
    if (state.voiceOutputEnabled) {
      // Speak the clean natural-language version, not the formatted display text
      const textToSpeak = data.spoken || data.message;
      speakText(textToSpeak);
    }
    addHistory(data.message.substring(0, 60) + '...');

    // Auto-open HUD terminal if terminal app was requested
    if (data.intent === 'open_app' && data.message && data.message.toLowerCase().includes('terminal')) {
      if (typeof window.openUltronTerminal === 'function') {
        window.openUltronTerminal();
      }
    }
  });

  state.socket.on('error', (data) => {
    setThinking(false);
    appendMessage('jarvis', `⚠ ${data.message}`, true);
  });

  state.socket.on('stopped', (data) => {
    setThinking(false);
    if (state.speechSynth) state.speechSynth.cancel();
    broadcastVoiceToPlasma(false);
    if (data && data.message) appendMessage('jarvis', data.message);
  });

  state.socket.on('proactive_alert', (data) => {
    if (!data || !data.message) return;
    appendMessage('jarvis', data.message);
    showToast('Ultron has an update for you');
  });
}

// ─── Thinking watchdog ────────────────────────────────────────
let _thinkingTimer = null;

// ─── Thinking Indicator ───────────────────────────────────────
const _thinkingPhrases = [
  'Thinking...',
  'Looking into that...',
  'Checking on this for you...',
  'Working on it...',
  'Putting that together...',
  'One moment...',
  'Checking that out...',
  'Thinking through this...',
];

function setThinking(active) {
  state.isThinking = active;
  thinkingEl.style.display = active ? 'flex' : 'none';
  if (active) {
    const txt = thinkingEl.querySelector('.thinking-text');
    if (txt) txt.textContent = _thinkingPhrases[Math.floor(Math.random() * _thinkingPhrases.length)];
  }
  sendBtn.disabled = active;
  if (active) chatMessages.scrollTop = chatMessages.scrollHeight;

  // Clear any existing watchdog
  if (_thinkingTimer) { clearTimeout(_thinkingTimer); _thinkingTimer = null; }

  // Safety: auto-reset after 12s so UI never gets permanently stuck
  if (active) {
    _thinkingTimer = setTimeout(() => {
      setThinking(false);
      appendMessage('jarvis', '⚠ Request timed out. Please try again, Sir.');
    }, 25000);
  }
}

// ─── Send Message ─────────────────────────────────────────────
function sendMessage(text) {
  text = (text || '').trim();
  const filesToSend = [...(state.pendingFiles || [])];

  if (!text && filesToSend.length === 0) return;
  // If stuck in thinking state, force-reset instead of dropping the message
  if (state.isThinking) setThinking(false);

  appendMessage('user', text, false, filesToSend);
  if (text) state.msgHistory.push(text);

  // Clear pending attachments & input
  clearPendingFiles();
  userInput.value = '';
  autoResize(userInput);
  setThinking(true);

  const payload = {
    message: text,
    files: filesToSend
  };

  if (state.socket && state.socket.connected) {
    state.socket.emit('message', payload);
  } else {
    // Socket disconnected: instant HTTP fallback so user is never ignored
    fetch('/api/chat', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Ultron-Token': getUltronToken()
      },
      body: JSON.stringify(payload)
    })
    .then(r => r.json())
    .then(data => {
      setThinking(false);
      appendMessage('jarvis', data.response || data.error);
      if (state.voiceOutputEnabled && data.response) {
        speakText(data.response);
      }
    })
    .catch(err => {
      setThinking(false);
      appendMessage('jarvis', 'Connection error: ' + err.message, true);
    });
  }
}

// ─── Subagent Permission Resolution ───────────────────────────
window.grantPermission = function(granted) {
  // Disable clicked buttons on the card immediately for clean UX
  const activeCards = document.querySelectorAll('.permission-card');
  activeCards.forEach(card => {
    const btns = card.querySelectorAll('.perm-btn');
    btns.forEach(b => {
      b.disabled = true;
      b.style.opacity = '0.5';
      b.style.pointerEvents = 'none';
    });
  });

  if (granted) {
    sendMessage("Yes, go ahead and run it");
  } else {
    sendMessage("No, don't run it");
  }
};

function appendMessage(role, text, isError = false, attachedFiles = []) {
  // Hide welcome message
  const welcome = chatMessages.querySelector('.welcome-msg');
  if (welcome) welcome.style.display = 'none';

  const now = new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' });
  const isJarvis = role === 'jarvis';

  const msgEl = document.createElement('div');
  msgEl.className = `msg ${role}`;

  const avatar = isJarvis ? 'U' : '⬡';
  const name   = isJarvis ? 'ULTRON' : 'YOU';

  // Render attached files if present
  let attachmentsHtml = '';
  if (attachedFiles && attachedFiles.length > 0) {
    attachmentsHtml = '<div class="msg-attachments-container">';
    attachedFiles.forEach(f => {
      if (f.type && f.type.startsWith('image/') && f.data) {
        attachmentsHtml += `
          <a href="${f.data}" target="_blank" title="View ${escapeHtml(f.name)}">
            <img src="${f.data}" alt="${escapeHtml(f.name)}" class="msg-image-preview" />
          </a>
        `;
      } else {
        const icon = f.name.endsWith('.py') ? '🐍' : f.name.endsWith('.json') ? '📋' : f.name.endsWith('.csv') ? '📊' : '📄';
        attachmentsHtml += `
          <div class="msg-file-card">
            <span>${icon}</span>
            <span>${escapeHtml(f.name)}</span>
          </div>
        `;
      }
    });
    attachmentsHtml += '</div>';
  }

  let parsedText = isJarvis
    ? (typeof marked !== 'undefined' ? marked.parse(text) : escapeHtml(text))
    : (text ? `<p>${escapeHtml(text)}</p>` : '');

  // Check if message references screenshot and inject preview
  if (isJarvis && text.includes('/static/screenshots/latest.png')) {
    const timestamp = Date.now();
    parsedText += `
      <div class="screenshot-preview-card" style="margin-top:12px; border:1px solid rgba(255,23,68,0.4); border-radius:6px; overflow:hidden; max-width:480px; background:#0c0c12;">
        <a href="/static/screenshots/latest.png?t=${timestamp}" target="_blank">
          <img src="/static/screenshots/latest.png?t=${timestamp}" alt="ULTRON Screenshot" style="width:100%; display:block; cursor:pointer;" title="Click to view full size" />
        </a>
        <div style="padding:6px 10px; font-size:0.75rem; color:rgba(255,255,255,0.6); display:flex; justify-content:space-between; align-items:center;">
          <span>🖥️ Captured Display</span>
          <a href="/static/screenshots/latest.png?t=${timestamp}" download="ultron_screenshot.png" style="color:#ff1744; text-decoration:none; font-weight:600;">Download 💾</a>
        </div>
      </div>
    `;
  }

  msgEl.innerHTML = `
    <div class="msg-avatar">${avatar}</div>
    <div class="msg-content">
      <div class="msg-meta">${name} · ${now}</div>
      <div class="msg-bubble${isError ? ' error' : ''}">
        ${attachmentsHtml}
        ${parsedText}
      </div>
    </div>
  `;

  chatMessages.appendChild(msgEl);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  saveChatHistory();
}

function escapeHtml(text) {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/\n/g, '<br>');
}

// ─── Clock ────────────────────────────────────────────────────
function initClock() {
  function updateClock() {
    const now = new Date();
    clockEl.textContent = now.toLocaleTimeString('en-US', {
      hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false
    });
  }
  updateClock();
  setInterval(updateClock, 1000);
}

// ─── System Stats ─────────────────────────────────────────────
function initSystemStats() {
  function fetchStats() {
    fetch('/api/status')
      .then(r => r.json())
      .then(data => {
        const m = data.metrics;
        if (!m) return;

        // CPU — from background sampler, always smooth and accurate
        const cpu = m.cpu_percent ?? 0;
        $('cpu-bar').style.width = cpu + '%';
        $('cpu-val').textContent = cpu.toFixed(1) + '%';

        // RAM
        const ram = m.ram_percent ?? 0;
        $('ram-bar').style.width = ram + '%';
        $('ram-val').textContent = ram.toFixed(1) + '%';

        // Disk
        const disk = m.disk_percent ?? 0;
        $('disk-bar').style.width = disk + '%';
        $('disk-val').textContent = disk.toFixed(1) + '%';

        // Battery (if present)
        if (m.battery_percent !== undefined) {
          const batEl = $('battery-val');
          if (batEl) batEl.textContent = m.battery_percent.toFixed(0) + '% ' + (m.battery_status === 'Charging' ? '⚡' : '🔋');
        }
      })
      .catch(() => {});
  }
  fetchStats();
  setInterval(fetchStats, 5000); // Poll every 5s for smooth live readings
}

// ─── ULTRON Voice Engine (Age of Ultron) ───────────────────────────────────
// Emulates James Spader's iconic vocal performance from Avengers: Age of Ultron:
// - Microsoft Natural Neural Baritone AI modeling (Christopher / Guy Online Natural)
// - Fundamental frequency deepened to menacing chest resonance (pitch: 0.72)
// - Theatrical, chilling, calculated cadence (rate: 0.86)
// - Full UI customization panel with real-time sliders and voice tester

let _cachedUltronVoice = null;
let _ultronPitch = parseFloat(localStorage.getItem('ultron_pitch') || '0.72');
let _ultronRate  = parseFloat(localStorage.getItem('ultron_rate') || '0.86');
let _selectedVoiceURI = localStorage.getItem('ultron_voice_uri') || '';

/**
 * Automatically select the closest Neural AI match to James Spader's Ultron:
 * Priority: Christopher Online (Natural) > Guy Online (Natural) > Eric > Other Natural > Google Male
 */
function getUltronVoice() {
  if (!state.speechSynth) return null;
  const voices = state.speechSynth.getVoices() || [];
  if (voices.length === 0) return null;

  // If user selected a specific voice from the Vocal Matrix
  if (_selectedVoiceURI) {
    const found = voices.find(v => (v.voiceURI === _selectedVoiceURI || v.name === _selectedVoiceURI));
    if (found) return found;
  }

  const en = voices.filter(v => (v.lang || '').toLowerCase().startsWith('en'));

  // 1. Christopher Online (Natural) — Theatrical, dark, articulate British/American baritone
  const christopher = en.find(v => v.name.includes('Christopher') && (v.name.includes('Natural') || v.name.includes('Online')));
  if (christopher) return christopher;

  // 2. Guy Online (Natural) — Powerful deep American neural baritone
  const guy = en.find(v => v.name.includes('Guy') && (v.name.includes('Natural') || v.name.includes('Online')));
  if (guy) return guy;

  // 3. Eric Online (Natural) — Deep measured male voice
  const eric = en.find(v => v.name.includes('Eric') && (v.name.includes('Natural') || v.name.includes('Online')));
  if (eric) return eric;

  // 4. Any other male Natural / Online voice
  const otherNatural = en.find(v => {
    const n = v.name.toLowerCase();
    return (n.includes('natural') || n.includes('online')) &&
           (n.includes('roger') || n.includes('steffan') || n.includes('brian') || n.includes('george') || n.includes('ryan') || n.includes('andrew'));
  });
  if (otherNatural) return otherNatural;

  // 5. Any Natural / Neural voice that is not female
  const anyNaturalMale = en.find(v => {
    const n = v.name.toLowerCase();
    return (n.includes('natural') || n.includes('neural')) &&
           !n.includes('female') && !n.includes('jenny') && !n.includes('aria') && !n.includes('zira') && !n.includes('hazel');
  });
  if (anyNaturalMale) return anyNaturalMale;

  // 6. Chrome Google Male voices
  const googleMale = en.find(v => v.name.toLowerCase().includes('google') && (v.name.toLowerCase().includes('uk english male') || v.name.toLowerCase().includes('us english')));
  if (googleMale) return googleMale;

  // 7. Fallback to any non-female English voice
  const anyMale = en.find(v => {
    const n = v.name.toLowerCase();
    return !n.includes('female') && !n.includes('zira') && !n.includes('hazel') && !n.includes('eva');
  });
  return anyMale || en[0] || voices[0] || null;
}

/**
 * Populate the voice selector dropdown in the Vocal Matrix modal
 */
function populateVoiceDropdown() {
  const select = $('voice-select');
  if (!select || !state.speechSynth) return;

  const voices = state.speechSynth.getVoices() || [];
  if (voices.length === 0) return;

  const currentVoice = getUltronVoice();
  select.innerHTML = '';

  const enVoices = voices.filter(v => (v.lang || '').toLowerCase().startsWith('en'));

  // Sort Natural / Neural voices to the very top
  enVoices.sort((a, b) => {
    const aNat = a.name.includes('Natural') || a.name.includes('Online') ? 1 : 0;
    const bNat = b.name.includes('Natural') || b.name.includes('Online') ? 1 : 0;
    return bNat - aNat;
  });

  enVoices.forEach(v => {
    const opt = document.createElement('option');
    opt.value = v.voiceURI || v.name;
    const isRecommended = (v.name.includes('Christopher') || v.name.includes('Guy')) && (v.name.includes('Natural') || v.name.includes('Online'));
    opt.textContent = `${v.name} ${isRecommended ? '⭐ (Ultron Recommended)' : ''}`;
    if (currentVoice && (v.voiceURI === currentVoice.voiceURI || v.name === currentVoice.name)) {
      opt.selected = true;
    }
    select.appendChild(opt);
  });
}

function initVoice() {
  state.speechSynth = window.speechSynthesis;
  if (state.speechSynth) {
    state.speechSynth.onvoiceschanged = () => {
      _cachedUltronVoice = null;
      populateVoiceDropdown();
    };
    populateVoiceDropdown();
  }

  // Setup Voice Matrix modal controls
  const btnSettings = $('btn-voice-settings');
  const overlay = $('voice-overlay');
  const btnClose = $('voice-close');
  const pitchSlider = $('voice-pitch');
  const rateSlider = $('voice-rate');
  const pitchVal = $('pitch-val');
  const rateVal = $('rate-val');
  const btnTest = $('btn-test-voice');
  const btnReset = $('btn-reset-voice');
  const voiceSelect = $('voice-select');

  if (pitchSlider) {
    pitchSlider.value = _ultronPitch;
    if (pitchVal) pitchVal.textContent = _ultronPitch.toFixed(2);
    pitchSlider.addEventListener('input', (e) => {
      _ultronPitch = parseFloat(e.target.value);
      if (pitchVal) pitchVal.textContent = _ultronPitch.toFixed(2);
      localStorage.setItem('ultron_pitch', _ultronPitch.toString());
    });
  }

  if (rateSlider) {
    rateSlider.value = _ultronRate;
    if (rateVal) rateVal.textContent = _ultronRate.toFixed(2);
    rateSlider.addEventListener('input', (e) => {
      _ultronRate = parseFloat(e.target.value);
      if (rateVal) rateVal.textContent = _ultronRate.toFixed(2);
      localStorage.setItem('ultron_rate', _ultronRate.toString());
    });
  }

  if (voiceSelect) {
    voiceSelect.addEventListener('change', (e) => {
      _selectedVoiceURI = e.target.value;
      localStorage.setItem('ultron_voice_uri', _selectedVoiceURI);
      _cachedUltronVoice = null;
    });
  }

  if (btnSettings && overlay) {
    btnSettings.addEventListener('click', () => {
      populateVoiceDropdown();
      overlay.classList.remove('hidden');
    });
  }

  if (btnClose && overlay) {
    btnClose.addEventListener('click', () => {
      overlay.classList.add('hidden');
    });
  }

  if (btnReset) {
    btnReset.addEventListener('click', () => {
      _ultronPitch = 0.72;
      _ultronRate = 0.86;
      _selectedVoiceURI = '';
      localStorage.removeItem('ultron_voice_uri');
      localStorage.setItem('ultron_pitch', '0.72');
      localStorage.setItem('ultron_rate', '0.86');
      if (pitchSlider) pitchSlider.value = 0.72;
      if (rateSlider) rateSlider.value = 0.86;
      if (pitchVal) pitchVal.textContent = '0.72';
      if (rateVal) rateVal.textContent = '0.86';
      _cachedUltronVoice = null;
      populateVoiceDropdown();
      showToast('Ultron vocal defaults restored', 'info');
    });
  }

  if (btnTest) {
    btnTest.addEventListener('click', () => {
      const who = state.ownerName || 'Sir';
      const testLines = [
        `Hey ${who}, everything's sounding crisp and clear on my end.`,
        `Good to go, ${who}. Whenever you're ready, just say the word.`,
        `Voice check complete, ${who}—how does the tone sound to you?`,
      ];
      const randomLine = testLines[Math.floor(Math.random() * testLines.length)];
      speakText(randomLine);
    });
  }

  // STT (Speech Recognition — Single utterance & Wake Word listener)
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SpeechRecognition) {
    state.recognition = new SpeechRecognition();
    state.recognition.continuous = false;
    state.recognition.interimResults = false;
    state.recognition.lang = 'en-US';

    state.recognition.onresult = (e) => {
      const transcript = e.results[0][0].transcript;
      userInput.value = transcript;
      stopVoiceInput();
      sendMessage(transcript);
    };

    state.recognition.onerror = () => stopVoiceInput();
    state.recognition.onend  = () => stopVoiceInput();

    // Continuous Wake Word listener ("Hey Ultron" / "Ultron")
    state.wakeRecognition = new SpeechRecognition();
    state.wakeRecognition.continuous = true;
    state.wakeRecognition.interimResults = false;
    state.wakeRecognition.lang = 'en-US';
    state.wakeRecognition.onresult = (e) => {
      const last = e.results[e.results.length - 1];
      if (!last || !last[0]) return;
      const heard = (last[0].transcript || '').trim();
      const match = heard.match(/(?:^|\b)(?:hey|ok|hi)?\s*ultron[,\s:]*(.*)$/i);
      if (match) {
        const trailing = (match[1] || '').trim();
        if (trailing) {
          sendMessage(trailing);
        } else {
          speakText(`Yes, ${state.ownerName || 'Sir'}?`);
          setTimeout(() => { if (!state.voiceInputActive) startVoiceInput(); }, 600);
        }
      }
    };
    state.wakeRecognition.onend = () => {
      if (state.wakeWordEnabled) {
        try { state.wakeRecognition.start(); } catch(err) {}
      }
    };
  }
}

/** Clean text for speech */
function _cleanForSpeech(text) {
  return text
    .replace(/```[\s\S]*?```/g, 'Code block omitted.')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/https?:\/\/\S+/g, 'link')
    .replace(/#{1,6}\s+/g, '')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\*([^*]+)\*/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/[•\-\*]\s+/g, '')
    .trim();
}

/**
 * Deliver speech with James Spader's Ultron tone:
 * - Natural Neural AI voice
 * - Low pitch (0.72) for menacing baritone depth
 * - Pacing (0.86) for articulate, chilling, deliberate cadence
 */
function speakText(text) {
  if (!state.voiceOutputEnabled || !state.speechSynth) return;

  const clean = _cleanForSpeech(text);
  if (!clean) return;

  // Stop any active utterance immediately
  state.speechSynth.cancel();

  // Create utterance
  const utt = new SpeechSynthesisUtterance(clean);
  utt.lang = 'en-US';

  // Apply Ultron James Spader acoustics
  utt.pitch  = _ultronPitch;
  utt.rate   = _ultronRate;
  utt.volume = 1.0;

  const voice = getUltronVoice();
  if (voice) {
    utt.voice = voice;
  }

  // Animate Plasma Ring on speech
  const orbContainer = $('plasma-orb-main');
  utt.onstart = () => {
    broadcastVoiceToPlasma(true, 1.35);
    if (orbContainer) orbContainer.classList.add('speaking');
  };
  utt.onend = () => {
    broadcastVoiceToPlasma(false);
    if (orbContainer) orbContainer.classList.remove('speaking');
  };
  utt.onerror = () => {
    broadcastVoiceToPlasma(false);
    if (orbContainer) orbContainer.classList.remove('speaking');
  };

  state.speechSynth.speak(utt);
}

function startVoiceInput() {
  if (!state.recognition) {
    showToast('Voice input not supported in this browser.', 'warn');
    return;
  }
  state.voiceInputActive = true;
  micBtn.classList.add('recording');
  broadcastVoiceToPlasma(true, 0.95);
  state.recognition.start();
}

function stopVoiceInput() {
  state.voiceInputActive = false;
  micBtn.classList.remove('recording');
  broadcastVoiceToPlasma(false);
  try { state.recognition.stop(); } catch(e) {}
}

// ─── History ──────────────────────────────────────────────────
function addHistory(text) {
  const histList = $('history-list');
  const item = document.createElement('div');
  item.className = 'history-item';
  item.textContent = text;
  item.title = text;
  item.addEventListener('click', () => {
    userInput.value = text;
    userInput.focus();
  });
  histList.prepend(item);
  // Keep only last 20
  while (histList.children.length > 20) {
    histList.removeChild(histList.lastChild);
  }
}

// ─── Quick Actions ────────────────────────────────────────────
function initQuickActions() {
  document.querySelectorAll('.qa-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const cmd = btn.dataset.cmd;
      if (cmd) sendMessage(cmd);
    });
  });
}

// ─── Controls ─────────────────────────────────────────────────
function triggerKillSwitch() {
  if (state.speechSynth) state.speechSynth.cancel();
  stopVoiceInput();
  if (state.wakeWordEnabled) toggleWakeWord(false);
  setThinking(false);
  broadcastVoiceToPlasma(false);
  if (state.socket && state.socket.connected) {
    state.socket.emit('stop');
  } else {
    fetch('/api/stop', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Ultron-Token': getUltronToken() }
    }).catch(() => {});
  }
  showToast('🛑 Stopped', 'warn');
}

function toggleWakeWord(forceState = null) {
  if (!state.wakeRecognition) {
    showToast('Wake word requires a browser supporting SpeechRecognition.', 'warn');
    return;
  }
  state.wakeWordEnabled = forceState !== null ? forceState : !state.wakeWordEnabled;
  const btn = $('btn-wake');
  if (btn) btn.classList.toggle('active', state.wakeWordEnabled);
  if (state.wakeWordEnabled) {
    try { state.wakeRecognition.start(); } catch(e) {}
    showToast('👂 Listening for "Hey Ultron"');
  } else {
    try { state.wakeRecognition.stop(); } catch(e) {}
    showToast('👂 Wake word paused');
  }
}

function initControls() {
  const profileBtn = $('btn-profile');
  if (profileBtn) {
    profileBtn.addEventListener('click', async () => {
      const entered = prompt('Enter your email address (Ultron will address you by name):', state.userEmail || '');
      if (entered === null) return;
      try {
        const res = await fetch('/api/profile', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Ultron-Token': getUltronToken() },
          body: JSON.stringify({ email: entered.trim() })
        });
        const data = await res.json();
        if (data.ok && data.profile) {
          state.ownerName = data.profile.name;
          state.userEmail = data.profile.email;
          profileBtn.textContent = state.ownerName;
          const welcomeOwner = $('welcome-owner');
          if (welcomeOwner) welcomeOwner.textContent = state.ownerName;
          showToast(`Signed in as ${state.ownerName}`);
        } else {
          showToast(data.error || 'Invalid email address', 'warn');
        }
      } catch (e) {
        showToast('Could not update profile', 'warn');
      }
    });
  }

  const wakeBtn = $('btn-wake');
  if (wakeBtn) wakeBtn.addEventListener('click', () => toggleWakeWord());

  const stopBtn = $('btn-stop');
  if (stopBtn) stopBtn.addEventListener('click', triggerKillSwitch);

  // Global keyboard shortcuts: Esc = Kill Switch, Hold Space (outside inputs) = Push-to-Talk
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      triggerKillSwitch();
      return;
    }
    const tag = (document.activeElement && document.activeElement.tagName) || '';
    if (e.code === 'Space' && !e.repeat && tag !== 'TEXTAREA' && tag !== 'INPUT' && tag !== 'SELECT') {
      e.preventDefault();
      if (!state.voiceInputActive) {
        state.pttActive = true;
        startVoiceInput();
      }
    }
  });
  document.addEventListener('keyup', (e) => {
    if (e.code === 'Space' && state.pttActive) {
      state.pttActive = false;
      stopVoiceInput();
    }
  });

  $('btn-voice').addEventListener('click', () => {
    $('btn-voice').classList.toggle('active');
    const active = $('btn-voice').classList.contains('active');
    showToast(active ? '🎤 Voice input ready — click or hold mic to speak' : '🎤 Voice input disabled');
  });

  $('btn-speak').addEventListener('click', () => {
    state.voiceOutputEnabled = !state.voiceOutputEnabled;
    // active class = voice ON (glowing); muted emoji when OFF
    $('btn-speak').classList.toggle('active', state.voiceOutputEnabled);
    $('btn-speak').textContent = state.voiceOutputEnabled ? '🔊' : '🔇';
    showToast(state.voiceOutputEnabled ? '🔊 Voice output: ON' : '🔇 Voice output: OFF');
    if (!state.voiceOutputEnabled && state.speechSynth) {
      state.speechSynth.cancel();
    }
  });

  $('btn-theme').addEventListener('click', () => {
    state.theme = state.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', state.theme === 'light' ? 'light' : '');
    $('btn-theme').textContent = state.theme === 'dark' ? '🌙' : '☀️';
  });

  $('btn-fullscreen').addEventListener('click', () => {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen();
    } else {
      document.exitFullscreen();
    }
  });

  // Push-to-Talk hold support + click toggle on mic button
  let pttHoldTimer = null;
  micBtn.addEventListener('mousedown', () => {
    pttHoldTimer = setTimeout(() => {
      if (!state.voiceInputActive) {
        state.pttActive = true;
        startVoiceInput();
      }
    }, 220);
  });
  micBtn.addEventListener('mouseup', () => {
    clearTimeout(pttHoldTimer);
    if (state.pttActive) {
      state.pttActive = false;
      stopVoiceInput();
    }
  });
  micBtn.addEventListener('click', () => {
    if (state.pttActive) return;
    if (state.voiceInputActive) {
      stopVoiceInput();
    } else {
      startVoiceInput();
    }
  });
}

// ─── PWA Installation ─────────────────────────────────────────
function initPWA() {
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/static/sw.js').catch(() => {});
  }

  let deferredPrompt = null;
  const installBtn = $('btn-install');

  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferredPrompt = e;
    if (installBtn) {
      installBtn.style.display = 'inline-flex';
      installBtn.addEventListener('click', async () => {
        if (!deferredPrompt) return;
        deferredPrompt.prompt();
        const { outcome } = await deferredPrompt.userChoice;
        if (outcome === 'accepted') {
          installBtn.style.display = 'none';
          showToast('ULTRON Desktop App Installed!');
        }
        deferredPrompt = null;
      });
    }
  });

  window.addEventListener('appinstalled', () => {
    if (installBtn) installBtn.style.display = 'none';
    showToast('ULTRON running in Standalone App Mode');
  });
}

// ─── Input Handlers ───────────────────────────────────────────
function initInputHandlers() {
  sendBtn.addEventListener('click', () => sendMessage(userInput.value));

  userInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage(userInput.value);
    }
  });

  userInput.addEventListener('input', () => autoResize(userInput));

  // Up arrow to recall last message
  let historyIndex = -1;
  userInput.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowUp' && userInput.value === '') {
      if (state.msgHistory.length > 0) {
        historyIndex = Math.min(historyIndex + 1, state.msgHistory.length - 1);
        userInput.value = state.msgHistory[state.msgHistory.length - 1 - historyIndex];
      }
    } else if (e.key === 'ArrowDown') {
      historyIndex = Math.max(historyIndex - 1, -1);
      userInput.value = historyIndex >= 0
        ? state.msgHistory[state.msgHistory.length - 1 - historyIndex]
        : '';
    } else {
      historyIndex = -1;
    }
  });

  // ─── File Attachment Handlers ────────────────────────────────
  const fileInput = $('file-input');
  const attachBtn = $('attach-btn');
  const inputWrapper = document.querySelector('.input-wrapper');

  if (attachBtn && fileInput) {
    attachBtn.addEventListener('click', () => {
      fileInput.click();
    });

    fileInput.addEventListener('change', (e) => {
      handleFilesSelected(e.target.files);
      fileInput.value = ''; // allow picking same file again
    });
  }

  // Drag and Drop files onto input wrapper
  if (inputWrapper) {
    inputWrapper.addEventListener('dragover', (e) => {
      e.preventDefault();
      e.stopPropagation();
      inputWrapper.classList.add('drag-over');
    });

    ['dragleave', 'dragend'].forEach(ev => {
      inputWrapper.addEventListener(ev, (e) => {
        e.preventDefault();
        e.stopPropagation();
        inputWrapper.classList.remove('drag-over');
      });
    });

    inputWrapper.addEventListener('drop', (e) => {
      e.preventDefault();
      e.stopPropagation();
      inputWrapper.classList.remove('drag-over');
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
        handleFilesSelected(e.dataTransfer.files);
      }
    });
  }

  // Paste files (e.g. screenshots from clipboard)
  window.addEventListener('paste', (e) => {
    if (e.clipboardData && e.clipboardData.files && e.clipboardData.files.length > 0) {
      // Don't intercept if focus is in another input field other than chat
      if (document.activeElement && document.activeElement.id === 'term-input') return;
      handleFilesSelected(e.clipboardData.files);
    }
  });
}

function handleFilesSelected(fileList) {
  if (!fileList || fileList.length === 0) return;

  Array.from(fileList).forEach(file => {
    // Max 15MB file size check
    if (file.size > 15 * 1024 * 1024) {
      showToast(`File "${file.name}" exceeds 15MB limit.`, 'warn');
      return;
    }

    const reader = new FileReader();
    const isImage = file.type.startsWith('image/');

    if (isImage) {
      reader.onload = (e) => {
        state.pendingFiles.push({
          name: file.name,
          type: file.type,
          size: file.size,
          data: e.target.result // Base64 data URL
        });
        renderPendingFiles();
      };
      reader.readAsDataURL(file);
    } else {
      // Read text/code/data files as text (or data URL if binary)
      const isText = (
        file.type.startsWith('text/') ||
        file.name.match(/\.(py|js|ts|html|css|json|md|txt|csv|xml|yaml|yml|sql|sh|bat|ps1|c|cpp|h|java|rb|php)$/i)
      );
      if (isText) {
        reader.onload = (e) => {
          state.pendingFiles.push({
            name: file.name,
            type: file.type || 'text/plain',
            size: file.size,
            text: e.target.result
          });
          renderPendingFiles();
        };
        reader.readAsText(file);
      } else {
        // Binary document (PDF, docx, etc.) read as data URL
        reader.onload = (e) => {
          state.pendingFiles.push({
            name: file.name,
            type: file.type || 'application/octet-stream',
            size: file.size,
            data: e.target.result
          });
          renderPendingFiles();
        };
        reader.readAsDataURL(file);
      }
    }
  });
}

function renderPendingFiles() {
  const bar = $('file-attachments-bar');
  if (!bar) return;

  if (!state.pendingFiles || state.pendingFiles.length === 0) {
    bar.innerHTML = '';
    bar.style.display = 'none';
    return;
  }

  bar.style.display = 'flex';
  bar.innerHTML = '';

  state.pendingFiles.forEach((file, idx) => {
    const chip = document.createElement('div');
    chip.className = 'file-chip';

    let previewHtml = '';
    if (file.type && file.type.startsWith('image/') && file.data) {
      previewHtml = `<img src="${file.data}" alt="${escapeHtml(file.name)}" class="file-chip-thumb" />`;
    } else {
      previewHtml = '<span>📎</span>';
    }

    chip.innerHTML = `
      ${previewHtml}
      <span class="chip-name" title="${escapeHtml(file.name)}">${escapeHtml(file.name)}</span>
      <button class="chip-remove" type="button" title="Remove attachment">✕</button>
    `;

    chip.querySelector('.chip-remove').addEventListener('click', (e) => {
      e.stopPropagation();
      state.pendingFiles.splice(idx, 1);
      renderPendingFiles();
    });

    bar.appendChild(chip);
  });
}

function clearPendingFiles() {
  state.pendingFiles = [];
  renderPendingFiles();
}

function autoResize(el) {
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, 120) + 'px';
}

// ─── Toast ────────────────────────────────────────────────────
let toastTimeout = null;
function showToast(msg, type = 'info') {
  clearTimeout(toastTimeout);
  toastEl.textContent = msg;
  toastEl.className = `toast show ${type}`;
  toastTimeout = setTimeout(() => {
    toastEl.classList.remove('show');
  }, 3000);
}

// ─── Particles ────────────────────────────────────────────────
function initParticles() {
  const canvas = $('particles-canvas');
  const ctx = canvas.getContext('2d');
  let particles = [];
  const N = 60;

  function resize() {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
  }
  resize();
  window.addEventListener('resize', resize);

  class Particle {
    constructor() { this.reset(); }
    reset() {
      this.x = Math.random() * canvas.width;
      this.y = Math.random() * canvas.height;
      this.r = Math.random() * 1.5 + 0.3;
      this.vx = (Math.random() - 0.5) * 0.3;
      this.vy = (Math.random() - 0.5) * 0.3;
      this.opacity = Math.random() * 0.5 + 0.1;
    }
    update() {
      this.x += this.vx;
      this.y += this.vy;
      if (this.x < 0 || this.x > canvas.width || this.y < 0 || this.y > canvas.height) {
        this.reset();
      }
    }
    draw() {
      ctx.beginPath();
      ctx.arc(this.x, this.y, this.r, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(0, 212, 255, ${this.opacity})`;
      ctx.fill();
    }
  }

  for (let i = 0; i < N; i++) particles.push(new Particle());

  function drawLines() {
    for (let i = 0; i < particles.length; i++) {
      for (let j = i + 1; j < particles.length; j++) {
        const dx = particles[i].x - particles[j].x;
        const dy = particles[i].y - particles[j].y;
        const dist = Math.sqrt(dx * dx + dy * dy);
        if (dist < 120) {
          ctx.beginPath();
          ctx.moveTo(particles[i].x, particles[i].y);
          ctx.lineTo(particles[j].x, particles[j].y);
          ctx.strokeStyle = `rgba(0, 212, 255, ${0.08 * (1 - dist / 120)})`;
          ctx.lineWidth = 0.5;
          ctx.stroke();
        }
      }
    }
  }

  function animate() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    particles.forEach(p => { p.update(); p.draw(); });
    drawLines();
    requestAnimationFrame(animate);
  }
  animate();
}

// ─── Terminal Panel ───────────────────────────────────────────
function initTerminal() {
  const overlay    = document.getElementById('terminal-overlay');
  const termOutput = document.getElementById('term-output');
  const termInput  = document.getElementById('term-input');
  const termCwd    = document.getElementById('term-cwd');
  const termRun    = document.getElementById('term-run');
  const termClose  = document.getElementById('term-close');
  const qaTermBtn  = document.getElementById('qa-terminal');

  if (!overlay) return;

  let currentCwd = null;
  let cmdHistory = [];
  let histIdx = -1;

  function openTerminal() {
    overlay.classList.remove('hidden');
    termInput.focus();
    if (termOutput.children.length === 0) {
      appendTermLine('system', '⚡ ULTRON Terminal — Type a command and press Enter or click RUN');
      appendTermLine('system', '📂 Working directory: ' + (currentCwd || '~'));
    }
  }
  window.openUltronTerminal = openTerminal;

  function closeTerminal() {
    overlay.classList.add('hidden');
  }

  if (qaTermBtn) qaTermBtn.addEventListener('click', openTerminal);
  if (termClose) termClose.addEventListener('click', closeTerminal);
  overlay.addEventListener('click', (e) => { if (e.target === overlay) closeTerminal(); });

  function appendTermLine(type, text) {
    const line = document.createElement('div');
    line.className = 'term-line term-' + type;
    line.textContent = text;
    termOutput.appendChild(line);
    termOutput.scrollTop = termOutput.scrollHeight;
  }

  async function runCommand() {
    const cmd = termInput.value.trim();
    if (!cmd) return;

    cmdHistory.unshift(cmd);
    histIdx = -1;
    termInput.value = '';

    appendTermLine('input', '$ ' + cmd);
    appendTermLine('system', '⏳ Executing...');

    try {
      const token = getUltronToken();
      const res = await fetch('/api/terminal', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Ultron-Token': token
        },
        body: JSON.stringify({ command: cmd, cwd: currentCwd }),
      });
      const data = await res.json();

      // Remove the "Executing..." line
      const lastLine = termOutput.lastElementChild;
      if (lastLine && lastLine.textContent === '⏳ Executing...') termOutput.removeChild(lastLine);

      if (data.stdout) {
        data.stdout.split('\n').forEach(l => appendTermLine('stdout', l));
      }
      if (data.stderr) {
        data.stderr.split('\n').forEach(l => appendTermLine('stderr', l));
      }
      const rc = data.returncode;
      appendTermLine(rc === 0 ? 'success' : 'error',
        `→ Exit ${rc} | Dir: ${data.cwd}`);

      // Update tracked cwd if command was cd
      if (cmd.toLowerCase().startsWith('cd ') && rc === 0 && data.cwd) {
        currentCwd = data.cwd;
        termCwd.textContent = data.cwd;
      } else if (data.cwd) {
        currentCwd = data.cwd;
        termCwd.textContent = data.cwd;
      }
    } catch (err) {
      const lastLine = termOutput.lastElementChild;
      if (lastLine && lastLine.textContent === '⏳ Executing...') termOutput.removeChild(lastLine);
      appendTermLine('error', '✗ Network error: ' + err.message);
    }

    termInput.focus();
  }

  termRun.addEventListener('click', runCommand);
  termInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { runCommand(); return; }
    if (e.key === 'ArrowUp') {
      histIdx = Math.min(histIdx + 1, cmdHistory.length - 1);
      if (cmdHistory[histIdx]) termInput.value = cmdHistory[histIdx];
    }
    if (e.key === 'ArrowDown') {
      histIdx = Math.max(histIdx - 1, -1);
      termInput.value = histIdx >= 0 ? cmdHistory[histIdx] : '';
    }
    if (e.key === 'Escape') closeTerminal();
  });
}

// ─── Location Widget ──────────────────────────────────────────
function initLocation() {
  const widget      = document.getElementById('location-widget');
  const locationTxt = document.getElementById('location-text');
  const closeBtn    = document.getElementById('location-close');

  if (!widget) return;
  if (closeBtn) closeBtn.addEventListener('click', () => widget.classList.add('hidden'));

  // Auto-detect location on load and show in HUD corner quietly
  function updateWidget(data) {
    if (data && data.city) {
      locationTxt.textContent = `📍 ${data.city}, ${data.region || data.country}`;
      widget.classList.remove('hidden');
    }
  }

  // 1. Precise Browser / Device GPS Sensor
  if ('geolocation' in navigator) {
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        fetch('/api/location', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ lat, lon })
        })
        .then(r => r.json())
        .then(updateWidget)
        .catch(() => {
          fetch('/api/location').then(r => r.json()).then(updateWidget);
        });
      },
      (err) => {
        // Fallback to IP geolocation if GPS permission not granted
        fetch('/api/location').then(r => r.json()).then(updateWidget);
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 300000 }
    );
  } else {
    fetch('/api/location').then(r => r.json()).then(updateWidget);
  }
}

// ─── Phase 5: Futuristic Command Dashboard ─────────────────────
function initDashboard() {
  const dashView    = $('dashboard-view');
  const chatMsgs    = $('chat-messages');
  const inputArea   = document.querySelector('.input-area');
  const thinkingBar = $('thinking');
  const btnDash     = $('btn-dashboard');
  const qaDash      = $('qa-dashboard');
  const btnBackChat = $('dash-back-chat');
  const btnRefresh  = $('dash-refresh');
  const memSearch   = $('dash-mem-search');
  const memCat      = $('dash-mem-cat');
  const memSearchBt = $('dash-mem-search-btn');
  const memNewInput = $('dash-mem-new');
  const memAddBtn   = $('dash-mem-add-btn');

  if (!dashView) return;

  let isOpen = false;
  function setDashboardOpen(open) {
    isOpen = open;
    dashView.classList.toggle('hidden', !open);
    if (chatMsgs) chatMsgs.style.display = open ? 'none' : '';
    if (inputArea) inputArea.style.display = open ? 'none' : '';
    if (thinkingBar && open) thinkingBar.style.display = 'none';
    if (btnDash) btnDash.classList.toggle('active', open);
    if (open) loadDashboard();
  }

  async function loadDashboard() {
    try {
      const res = await fetch('/api/dashboard');
      const data = await res.json();
      if (!data.ok) return;
      renderDashboardStatus(data);
      renderAuditFeed(data.recent_actions || []);
      renderMemoryList((data.memory && data.memory.items) || [], (data.memory && data.memory.stats) || {});
    } catch (e) {
      showToast('Could not load dashboard snapshot', 'warn');
    }
  }

  function renderDashboardStatus(data) {
    const st = data.status || {};
    const m  = st.metrics || {};
    const pill = $('dash-online-pill');
    if (pill) {
      pill.textContent = st.kill_switch ? 'PAUSED' : 'ONLINE';
      pill.className = 'dash-pill ' + (st.kill_switch ? 'dash-pill-warn' : 'dash-pill-ok');
    }
    const kv = $('dash-status-grid');
    if (kv) {
      kv.innerHTML = `
        <div class="dash-kv"><div class="dash-kv-label">Active User</div><div class="dash-kv-val">${escapeHtml(st.owner || 'Sir')}${st.email ? ' · ' + escapeHtml(st.email) : ''}</div></div>
        <div class="dash-kv"><div class="dash-kv-label">Telemetry</div><div class="dash-kv-val">CPU ${m.cpu ?? '--'}% · RAM ${m.ram ?? '--'}% · DISK ${m.disk ?? '--'}%</div></div>
        <div class="dash-kv"><div class="dash-kv-label">Folders Granted</div><div class="dash-kv-val">${((data.permissions && data.permissions.allowed_folders) || []).length} allowlisted</div></div>
        <div class="dash-kv"><div class="dash-kv-label">Pending Gate</div><div class="dash-kv-val">${st.pending_permission ? 'Awaiting confirmation' : 'Clear'}</div></div>
      `;
    }
    const mini = $('dash-integrations-mini');
    if (mini) {
      mini.innerHTML = (data.integrations || []).map(i =>
        `<span class="int-chip ${i.configured ? 'on' : ''}" title="${escapeHtml(i.detail)}">${i.configured ? '●' : '○'} ${escapeHtml(i.name)}</span>`
      ).join('');
    }
  }

  function renderAuditFeed(entries) {
    const list = $('dash-audit-list');
    const count = $('dash-audit-count');
    if (count) count.textContent = `${entries.length} events`;
    if (!list) return;
    if (!entries.length) {
      list.innerHTML = '<div class="set-hint">No logged actions yet.</div>';
      return;
    }
    list.innerHTML = entries.map(e => {
      const stage = escapeHtml(e.stage || 'act');
      const ts = escapeHtml((e.timestamp || '').replace('T', ' ').slice(0, 19));
      const detail = escapeHtml(e.detail || e.event || '');
      const ev = escapeHtml(e.event || '');
      return `<div class="audit-row"><div class="audit-meta"><span class="stage-tag ${stage}">${stage}</span><strong>${ev}</strong></div><span class="audit-detail">${detail}</span><span class="audit-time">${ts}</span></div>`;
    }).join('');
  }

  function renderMemoryList(items, stats) {
    const list = $('dash-mem-list');
    const count = $('dash-mem-count');
    const total = (stats && typeof stats.total === 'number') ? stats.total : items.length;
    if (count) count.textContent = `${total} stored`;
    if (!list) return;
    if (!items.length) {
      list.innerHTML = '<div class="set-hint">No matching memories found.</div>';
      return;
    }
    list.innerHTML = items.map(item => `
      <div class="mem-row">
        <div class="audit-meta">
          <span class="stage-tag">${escapeHtml(item.category || 'fact')}</span>
          <span>#${item.id}</span>
        </div>
        <span class="audit-detail">${escapeHtml(item.content || '')}</span>
        <button class="dash-btn-danger mem-forget-btn" data-id="${item.id}">Forget</button>
      </div>
    `).join('');

    list.querySelectorAll('.mem-forget-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const id = parseInt(btn.dataset.id, 10);
        try {
          const res = await fetch('/api/memory', {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json', 'X-Ultron-Token': getUltronToken() },
            body: JSON.stringify({ id })
          });
          const out = await res.json();
          if (out.ok) {
            showToast(`Forgot memory #${id}`);
            searchMemories();
          }
        } catch (e) { showToast('Could not remove memory', 'warn'); }
      });
    });
  }

  async function searchMemories() {
    const q = (memSearch && memSearch.value.trim()) || '';
    const cat = (memCat && memCat.value) || '';
    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (cat) params.set('category', cat);
    try {
      const res = await fetch('/api/memory?' + params.toString());
      const data = await res.json();
      if (data.ok) renderMemoryList(data.memories || [], data.stats || {});
    } catch (e) {}
  }

  if (btnDash) btnDash.addEventListener('click', () => setDashboardOpen(!isOpen));
  if (qaDash) qaDash.addEventListener('click', () => setDashboardOpen(true));
  if (btnBackChat) btnBackChat.addEventListener('click', () => setDashboardOpen(false));
  if (btnRefresh) btnRefresh.addEventListener('click', loadDashboard);
  if (memSearchBt) memSearchBt.addEventListener('click', searchMemories);
  if (memCat) memCat.addEventListener('change', searchMemories);
  if (memSearch) memSearch.addEventListener('keydown', (e) => { if (e.key === 'Enter') searchMemories(); });

  if (memAddBtn && memNewInput) {
    memAddBtn.addEventListener('click', async () => {
      const content = memNewInput.value.trim();
      if (!content) return;
      try {
        const res = await fetch('/api/memory', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Ultron-Token': getUltronToken() },
          body: JSON.stringify({ content })
        });
        const data = await res.json();
        if (data.ok) {
          memNewInput.value = '';
          showToast('Saved to long-term memory');
          searchMemories();
        } else {
          showToast(data.error || 'Could not save memory', 'warn');
        }
      } catch (e) { showToast('Error saving memory', 'warn'); }
    });
  }
}

// ─── Phase 5: Unified Settings Modal ───────────────────────────
function initSettingsModal() {
  const overlay  = $('settings-overlay');
  const btnOpen  = $('btn-settings');
  const qaOpen   = $('qa-settings');
  const btnClose = $('settings-close');
  if (!overlay) return;

  function openSettings(tabName = null) {
    overlay.classList.remove('hidden');
    if (tabName) activateTab(tabName);
    loadSettingsSnapshot();
  }

  function activateTab(name) {
    overlay.querySelectorAll('.stab').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
    overlay.querySelectorAll('.stab-pane').forEach(p => p.classList.toggle('active', p.dataset.pane === name));
  }

  overlay.querySelectorAll('.stab').forEach(b => {
    b.addEventListener('click', () => activateTab(b.dataset.tab));
  });
  if (btnOpen) btnOpen.addEventListener('click', () => openSettings());
  if (qaOpen) qaOpen.addEventListener('click', () => openSettings());
  if (btnClose) btnClose.addEventListener('click', () => overlay.classList.add('hidden'));
  overlay.addEventListener('click', (e) => { if (e.target === overlay) overlay.classList.add('hidden'); });

  const pitchIn = $('set-voice-pitch');
  const rateIn  = $('set-voice-rate');
  if (pitchIn) pitchIn.addEventListener('input', () => { const el = $('set-pitch-val'); if (el) el.textContent = parseFloat(pitchIn.value).toFixed(2); });
  if (rateIn) rateIn.addEventListener('input', () => { const el = $('set-rate-val'); if (el) el.textContent = parseFloat(rateIn.value).toFixed(2); });

  const testVoiceBtn = $('set-test-voice');
  if (testVoiceBtn) {
    testVoiceBtn.addEventListener('click', () => {
      speakText(`Systems check complete, ${state.ownerName || 'Sir'}. Voice parameters active.`);
    });
  }

  async function loadSettingsSnapshot() {
    try {
      const [setRes, permRes] = await Promise.all([fetch('/api/settings'), fetch('/api/permissions')]);
      const data = await setRes.json();
      const permData = await permRes.json();
      if (data.ok) {
        const s = data.settings || {};
        const p = s.personality || {};
        const v = s.voice || {};
        const prof = data.profile || {};
        const pro = data.proactive || {};

        if ($('set-voice-out')) $('set-voice-out').checked = v.voice_output_enabled !== undefined ? !!v.voice_output_enabled : state.voiceOutputEnabled;
        if ($('set-wake-word')) $('set-wake-word').checked = !!state.wakeWordEnabled;
        if (pitchIn) { pitchIn.value = v.pitch || _ultronPitch; if ($('set-pitch-val')) $('set-pitch-val').textContent = parseFloat(pitchIn.value).toFixed(2); }
        if (rateIn) { rateIn.value = v.rate || _ultronRate; if ($('set-rate-val')) $('set-rate-val').textContent = parseFloat(rateIn.value).toFixed(2); }

        // Mirror available SpeechSynthesis voices
        const vs = $('set-voice-select');
        if (vs && state.speechSynth) {
          const voices = state.speechSynth.getVoices();
          vs.innerHTML = '<option value="">Auto (Default Neural)</option>' + voices.map(vo =>
            `<option value="${escapeHtml(vo.voiceURI)}" ${vo.voiceURI === _selectedVoiceURI ? 'selected' : ''}>${escapeHtml(vo.name)} (${escapeHtml(vo.lang)})</option>`
          ).join('');
        }

        if ($('set-user-email')) $('set-user-email').value = prof.email || '';
        if ($('set-persona-style')) $('set-persona-style').value = p.persona_style || 'calm_witty';
        if ($('set-conciseness')) $('set-conciseness').value = p.conciseness || 'concise';
        if ($('set-humor')) $('set-humor').value = p.humor_level || 'dry_wit';
        if ($('set-custom-directive')) $('set-custom-directive').value = p.custom_directive || '';

        if ($('set-proactive-enabled')) $('set-proactive-enabled').checked = pro.proactive_enabled !== false;
        if ($('set-suggestions-enabled')) $('set-suggestions-enabled').checked = pro.suggestions_enabled !== false;
        if ($('set-briefing-topics')) $('set-briefing-topics').value = (pro.briefing_topics || []).join(', ');
        if ($('set-cooldown-turns')) $('set-cooldown-turns').value = pro.suggestion_cooldown_turns || 3;

        renderIntegrationsCards(data.integrations || []);
      }
      if (permData.ok) renderPermFolders(permData.allowed_folders || []);
    } catch (e) {}
  }

  function renderIntegrationsCards(items) {
    const box = $('set-integrations-list');
    if (!box) return;
    box.innerHTML = items.map(i => `
      <div class="int-card">
        <div class="int-card-top">
          <span>${escapeHtml(i.name)}</span>
          <span class="dash-pill ${i.configured ? 'dash-pill-ok' : 'dash-pill-warn'}">${i.configured ? 'READY' : 'SETUP'}</span>
        </div>
        <div class="int-card-role">${escapeHtml(i.role)}</div>
        <div class="int-card-detail">${escapeHtml(i.detail)}</div>
      </div>
    `).join('');
  }

  function renderPermFolders(folders) {
    const list = $('set-perm-list');
    if (!list) return;
    if (!folders.length) {
      list.innerHTML = '<div class="set-hint">No local folders allowlisted yet. Ultron will ask before accessing any folder.</div>';
      return;
    }
    list.innerHTML = folders.map(f => `
      <div class="perm-folder-row">
        <span class="audit-detail">${escapeHtml(f)}</span>
        <button class="dash-btn-danger perm-revoke-btn" data-folder="${escapeHtml(f)}">Revoke</button>
      </div>
    `).join('');
    list.querySelectorAll('.perm-revoke-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const res = await fetch('/api/permissions', {
          method: 'DELETE',
          headers: { 'Content-Type': 'application/json', 'X-Ultron-Token': getUltronToken() },
          body: JSON.stringify({ folder: btn.dataset.folder })
        });
        const out = await res.json();
        if (out.ok) {
          showToast('Folder access revoked');
          renderPermFolders(out.allowed_folders || []);
        }
      });
    });
  }

  const saveVoiceBtn = $('set-save-voice');
  if (saveVoiceBtn) {
    saveVoiceBtn.addEventListener('click', async () => {
      const voiceOut = $('set-voice-out') ? $('set-voice-out').checked : true;
      const wakeOn   = $('set-wake-word') ? $('set-wake-word').checked : false;
      const pitch    = parseFloat(($('set-voice-pitch') && $('set-voice-pitch').value) || _ultronPitch);
      const rate     = parseFloat(($('set-voice-rate') && $('set-voice-rate').value) || _ultronRate);
      const vs       = $('set-voice-select');

      state.voiceOutputEnabled = voiceOut;
      if ($('btn-speak')) {
        $('btn-speak').classList.toggle('active', voiceOut);
        $('btn-speak').textContent = voiceOut ? '🔊' : '🔇';
      }
      if (wakeOn !== state.wakeWordEnabled) toggleWakeWord(wakeOn);

      _ultronPitch = pitch;
      _ultronRate  = rate;
      localStorage.setItem('ultron_pitch', String(pitch));
      localStorage.setItem('ultron_rate', String(rate));
      if (vs) {
        _selectedVoiceURI = vs.value;
        localStorage.setItem('ultron_voice_uri', _selectedVoiceURI);
        _cachedUltronVoice = null;
      }

      const res = await fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Ultron-Token': getUltronToken() },
        body: JSON.stringify({ voice: { voice_output_enabled: voiceOut, wake_word_enabled: wakeOn, pitch, rate } })
      });
      if ((await res.json()).ok) showToast('Voice settings saved');
    });
  }

  const savePersBtn = $('set-save-personality');
  if (savePersBtn) {
    savePersBtn.addEventListener('click', async () => {
      const email = ($('set-user-email') && $('set-user-email').value.trim()) || '';
      if (email) {
        const profRes = await fetch('/api/profile', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Ultron-Token': getUltronToken() },
          body: JSON.stringify({ email })
        });
        const profOut = await profRes.json();
        if (!profOut.ok) {
          showToast(profOut.error || 'Invalid email', 'warn');
          return;
        }
        state.ownerName = profOut.profile.name;
        state.userEmail = profOut.profile.email;
        if ($('btn-profile')) $('btn-profile').textContent = state.ownerName;
        if ($('welcome-owner')) $('welcome-owner').textContent = state.ownerName;
      }
      const res = await fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Ultron-Token': getUltronToken() },
        body: JSON.stringify({
          personality: {
            persona_style: $('set-persona-style').value,
            conciseness: $('set-conciseness').value,
            humor_level: $('set-humor').value,
            custom_directive: $('set-custom-directive').value.trim(),
          }
        })
      });
      if ((await res.json()).ok) showToast('Identity & personality updated');
    });
  }

  const permAddBtn = $('set-perm-add');
  if (permAddBtn) {
    permAddBtn.addEventListener('click', async () => {
      const folder = ($('set-perm-folder') && $('set-perm-folder').value.trim()) || '';
      if (!folder) return;
      const res = await fetch('/api/permissions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Ultron-Token': getUltronToken() },
        body: JSON.stringify({ folder })
      });
      const out = await res.json();
      if (out.ok) {
        $('set-perm-folder').value = '';
        showToast('Folder granted');
        renderPermFolders(out.allowed_folders || []);
      } else {
        showToast(out.error || out.message || 'Could not allow folder', 'warn');
      }
    });
  }

  const saveProBtn = $('set-save-proactive');
  if (saveProBtn) {
    saveProBtn.addEventListener('click', async () => {
      const topicsRaw = ($('set-briefing-topics') && $('set-briefing-topics').value) || '';
      const topics = topicsRaw.split(',').map(t => t.trim()).filter(Boolean);
      const cooldown = parseInt(($('set-cooldown-turns') && $('set-cooldown-turns').value) || '3', 10);
      const res = await fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Ultron-Token': getUltronToken() },
        body: JSON.stringify({
          proactive: {
            proactive_enabled: $('set-proactive-enabled').checked,
            suggestions_enabled: $('set-suggestions-enabled').checked,
            suggestion_cooldown_turns: isNaN(cooldown) ? 3 : cooldown,
            briefing_topics: topics,
          }
        })
      });
      if ((await res.json()).ok) showToast('Proactive preferences saved');
    });
  }
}
