"""Streamlit UI for Vazhikatti — Real-Time Local India Government Services & Document AI Agent."""

from __future__ import annotations

import base64
import html
import json
import os
from pathlib import Path
from dotenv import load_dotenv
import streamlit as st
import streamlit.components.v1 as components

from src.agent import GovDocAgent
from src.auth import LocalAuthStore, UserProfile
from src.i18n import LANGUAGE_BY_CODE, SUPPORTED_LANGUAGES, get_auth_strings, get_toolkit_strings, get_ui_strings
from src.knowledge_base import KnowledgeBase
from src.llm_provider import OllamaProvider, create_llm_client
from src.toolkit import (
    BCP47_BY_LANG,
    HOUSEHOLD_ASSETS,
    LIFE_EVENTS,
    OFFICIAL_SERVICE_INFO,
    OWNABLE_DOCS,
    PORTAL_UPLOAD_PRESETS,
    RESCUE_PLAYBOOKS,
    TARGET_SERVICES,
    analyze_identity_mismatch,
    apply_voice_command_to_checklist,
    build_life_event_roadmap,
    build_printable_pack_html,
    check_and_optimize_upload,
    get_localized_label,
    get_localized_rescue_playbook,
    get_localized_upload_preset_label,
    get_state_overlay,
    LOCALIZED_HOUSEHOLD_ASSETS,
    LOCALIZED_LIFE_EVENT_TITLES,
    LOCALIZED_OWNABLE_DOCS,
    LOCALIZED_RESCUE_TITLES,
    LOCALIZED_TARGET_SERVICES,
    solve_unlock_path,
    verify_portal_or_message,
)

load_dotenv()

INDIAN_STATES = [
    "Not specified",
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Delhi (NCT)",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jammu & Kashmir",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
    "Chandigarh",
    "Puducherry",
]

SHORT_SERVICE_LABELS = {
    "driving_license": "Driving Licence",
    "passport": "Indian Passport",
    "pan_card": "PAN Card",
    "voter_id": "Voter ID (EPIC)",
    "aadhaar": "Aadhaar Card",
    "state_certificates": "State Certificates",
    "ration_card": "Ration Card",
    "birth_marriage_cert": "Birth / Marriage Cert",
    "epfo_uan": "EPFO / PF & UAN",
    "pm_kisan": "PM-KISAN",
    "scholarship_nsp": "NSP Scholarship",
}


@st.cache_resource
def load_kb() -> KnowledgeBase:
    return KnowledgeBase()


@st.cache_resource
def load_auth_store() -> LocalAuthStore:
    db_url = get_config("DATABASE_URL", "")
    return LocalAuthStore(database_url=db_url)


ASSETS_DIR = Path(__file__).resolve().parent / "assets"
LOGO_PNG_PATH = ASSETS_DIR / "logo.png"
LOGO_SVG_PATH = ASSETS_DIR / "logo.svg"


@st.cache_data
def get_logo_html(size_px: int = 40) -> str:
    """Render the realistic 3D Vazhikatti PNG logo (with SVG fallback) scaled cleanly."""
    if LOGO_PNG_PATH.exists():
        b64 = base64.b64encode(LOGO_PNG_PATH.read_bytes()).decode("ascii")
        return (
            f'<img src="data:image/png;base64,{b64}" width="{size_px}" height="{size_px}" '
            f'alt="Vazhikatti logo" style="display:block;border-radius:22%;'
            f'filter:drop-shadow(0 4px 10px rgba(0,0,0,0.45));" />'
        )
    if LOGO_SVG_PATH.exists():
        raw = LOGO_SVG_PATH.read_text(encoding="utf-8")
        return raw.replace('width="128" height="128"', f'width="{size_px}" height="{size_px}"', 1)
    return ""


@st.cache_data(ttl=10, show_spinner=False)
def cached_ollama_status(base_url: str) -> tuple[bool, list[str], str]:
    return OllamaProvider.check_status(base_url)


def get_config(key: str, default: str = "") -> str:
    """Read configuration from environment variables or Streamlit Cloud st.secrets."""
    env_val = os.getenv(key)
    if env_val:
        return env_val
    try:
        secret_val = st.secrets.get(key)
        if secret_val is not None:
            return str(secret_val)
    except Exception:
        pass
    return default


def resolve_default_provider() -> str:
    """Pick default LLM provider: explicit config -> cloud secret key -> local Ollama."""
    explicit = get_config("LLM_PROVIDER", "").strip().lower()
    if explicit in {"ollama", "offline", "gemini", "groq"}:
        return explicit
    if get_config("GEMINI_API_KEY"):
        return "gemini"
    if get_config("GROQ_API_KEY"):
        return "groq"
    return "ollama"


def init_session_state() -> None:
    defaults = {
        "auth_user": None,
        "last_saved_snapshot": None,
        "messages": [],
        "active_service_id": None,
        "active_subtype_id": None,
        "checked_docs": {},
        "pending_checkbox_sync": {},
        "pending_prompt": None,
        "last_web_results": [],
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        /* Trim Streamlit chrome cleanly without clipping the hero header */
        header[data-testid="stHeader"] {
            background: transparent !important;
            height: 2.5rem !important;
        }
        section[data-testid="stMain"] > div[data-testid="stMainBlockContainer"],
        .block-container,
        [data-testid="stMainBlockContainer"] {
            width: 100% !important;
            max-width: 100% !important;
            padding-top: 1.15rem !important;
            padding-bottom: 0.5rem !important;
            padding-left: 1.5rem !important;
            padding-right: 1.5rem !important;
        }
        [data-testid="stAppDeployButton"],
        [data-testid="stHeaderActionElements"] {
            display: none !important;
        }
        [data-testid="stElementContainer"]:has(iframe[height="0"]) {
            display: none !important;
            margin: 0 !important;
            padding: 0 !important;
        }
        section[data-testid="stSidebar"] .block-container {
            padding-top: 1.25rem !important;
            padding-bottom: 1.25rem !important;
        }
        @media (max-width: 1120px) {
            [data-testid="stHorizontalBlock"]:has([data-testid="stTabs"]) {
                flex-wrap: wrap !important;
            }
            [data-testid="stHorizontalBlock"]:has([data-testid="stTabs"]) > [data-testid="stColumn"] {
                width: 100% !important;
                flex: 1 1 100% !important;
                min-width: 100% !important;
            }
        }

        /* Prevent button text truncation across suggestion, service & portal buttons */
        [data-testid="stVerticalBlockBorderWrapper"],
        [data-testid="stVerticalBlockBorderWrapper"] > div {
            overflow-x: hidden !important;
        }
        [data-testid="stVerticalBlockBorderWrapper"] > div {
            padding-left: 0.35rem !important;
            padding-right: 0.35rem !important;
        }
        [data-testid="stMarkdownContainer"],
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li,
        [data-testid="stMarkdownContainer"] code,
        .vz-meta-box,
        .vz-meta-box a {
            overflow-wrap: anywhere !important;
            word-break: break-word !important;
            white-space: normal !important;
            max-width: 100% !important;
        }
        .stButton > button,
        .stDownloadButton > button,
        .stLinkButton > a {
            white-space: normal !important;
            overflow-wrap: break-word !important;
            word-break: normal !important;
            height: auto !important;
            min-height: 2.55rem;
            padding: 0.5rem 0.85rem !important;
            text-align: left !important;
            justify-content: flex-start !important;
            line-height: 1.35 !important;
            border-radius: 10px !important;
            border: 1px solid rgba(148, 163, 184, 0.22) !important;
            transition: border-color 0.15s ease, background-color 0.15s ease;
        }
        .stButton > button:hover,
        .stDownloadButton > button:hover,
        .stLinkButton > a:hover {
            border-color: rgba(56, 189, 248, 0.65) !important;
        }
        .stButton > button *,
        .stDownloadButton > button *,
        .stLinkButton > a * {
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: clip !important;
            text-align: left !important;
        }
        .stButton > button p,
        .stDownloadButton > button p,
        .stLinkButton > a p {
            margin: 0 !important;
        }

        /* Hero bar & subtle status pills */
        .vz-hero {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 0.5rem;
            padding-bottom: 0.4rem;
            margin-bottom: 0.45rem;
            border-bottom: 1px solid rgba(148, 163, 184, 0.16);
        }
        h1.vz-title,
        .stMarkdown h1.vz-title {
            margin: 0 !important;
            padding: 0 !important;
            font-size: 1.2rem !important;
            font-weight: 700 !important;
            line-height: 1.25 !important;
            letter-spacing: -0.015em !important;
            color: #F8FAFC !important;
        }
        .vz-subtitle {
            margin: 0.15rem 0 0 0;
            font-size: 0.86rem;
            color: #94A3B8;
        }
        .vz-pill-row {
            display: flex;
            flex-wrap: wrap;
            gap: 0.45rem;
            align-items: center;
        }
        .vz-pill {
            display: inline-flex;
            align-items: center;
            gap: 0.35rem;
            padding: 0.28rem 0.7rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            background: rgba(56, 189, 248, 0.12);
            color: #7DD3FC;
            border: 1px solid rgba(56, 189, 248, 0.28);
        }
        .vz-pill--ok {
            background: rgba(16, 185, 129, 0.12);
            color: #6EE7B7;
            border-color: rgba(16, 185, 129, 0.28);
        }
        .vz-pill--warn {
            background: rgba(245, 158, 11, 0.12);
            color: #FCD34D;
            border-color: rgba(245, 158, 11, 0.28);
        }
        .vz-meta-box {
            padding: 0.7rem 0.9rem;
            border-radius: 10px;
            background: rgba(15, 23, 42, 0.55);
            border: 1px solid rgba(148, 163, 184, 0.18);
            font-size: 0.88rem;
            line-height: 1.45;
            margin: 0.5rem 0 0.75rem 0;
        }
        .vz-section-label {
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: #94A3B8;
            margin: 0.25rem 0 0.5rem 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def inject_chat_mic_button(lang_code: str) -> None:
    """Inject a compact Voice Input mic icon directly beside the send arrow inside st.chat_input."""
    bcp47 = BCP47_BY_LANG.get(lang_code, "en-IN")
    lang_js = json.dumps(bcp47)
    components.html(
        f"""
        <script>
          const bcpLang = {lang_js};
          const pWin = window.parent;
          const doc = pWin.document;
          pWin.__vzVoiceLang = bcpLang;

          function attachMic() {{
            const chatRoot = doc.querySelector('[data-testid="stChatInput"]');
            if (!chatRoot) return false;
            const sendBtn =
              chatRoot.querySelector('button[data-testid="stChatInputSubmitButton"]') ||
              chatRoot.querySelector('button:last-of-type');
            const textarea =
              chatRoot.querySelector('textarea') ||
              doc.querySelector('textarea[data-testid="stChatInputTextArea"]');
            if (!sendBtn || !textarea) return false;

            const existing = doc.getElementById('vz-inline-mic');
            if (existing) {{
              existing.title = 'Voice input (' + pWin.__vzVoiceLang + ')';
              existing.setAttribute('aria-label', 'Voice input (' + pWin.__vzVoiceLang + ')');
              return true;
            }}

            const parent = sendBtn.parentElement;
            if (parent) {{
              parent.style.display = 'flex';
              parent.style.alignItems = 'center';
              parent.style.gap = '4px';
            }}

            const micBtn = doc.createElement('button');
            micBtn.id = 'vz-inline-mic';
            micBtn.type = 'button';
            micBtn.title = 'Voice input (' + pWin.__vzVoiceLang + ')';
            micBtn.setAttribute('aria-label', 'Voice input (' + pWin.__vzVoiceLang + ')');
            micBtn.style.cssText =
              'background:transparent;border:none;border-radius:8px;width:32px;height:32px;' +
              'display:inline-flex;align-items:center;justify-content:center;cursor:pointer;' +
              'color:#94a3b8;padding:0;transition:color 0.15s ease,background-color 0.15s ease;';
            micBtn.innerHTML =
              '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
              '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/>' +
              '<path d="M19 10v2a7 7 0 0 1-14 0v-2"/>' +
              '<line x1="12" x2="12" y1="19" y2="22"/>' +
              '</svg>';

            micBtn.onmouseenter = () => {{
              if (!pWin.__vzRecActive) micBtn.style.color = '#38bdf8';
            }};
            micBtn.onmouseleave = () => {{
              if (!pWin.__vzRecActive) micBtn.style.color = '#94a3b8';
            }};

            micBtn.onclick = (ev) => {{
              ev.preventDefault();
              ev.stopPropagation();
              const SR = pWin.SpeechRecognition || pWin.webkitSpeechRecognition;
              if (!SR) {{
                textarea.placeholder = 'Use Chrome/Edge mic or press Win+H to dictate';
                textarea.focus();
                return;
              }}
              if (pWin.__vzRecActive) {{
                pWin.__vzRecActive.stop();
                return;
              }}
              const rec = new SR();
              pWin.__vzRecActive = rec;
              rec.lang = pWin.__vzVoiceLang || 'en-IN';
              rec.interimResults = true;
              rec.maxAlternatives = 1;
              micBtn.style.color = '#ef4444';
              micBtn.style.backgroundColor = 'rgba(239, 68, 68, 0.14)';
              const origPlaceholder = textarea.placeholder;
              textarea.placeholder = 'Listening (' + rec.lang + ')...';

              let finalTranscript = '';
              const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;

              rec.onresult = (e) => {{
                let interim = '';
                for (let i = e.resultIndex; i < e.results.length; i++) {{
                  const chunk = e.results[i][0].transcript;
                  if (e.results[i].isFinal) {{
                    finalTranscript += chunk + ' ';
                  }} else {{
                    interim += chunk;
                  }}
                }}
                const liveText = (finalTranscript + interim).trim();
                if (liveText) {{
                  setter.call(textarea, liveText);
                  textarea.dispatchEvent(new Event('input', {{ bubbles: true }}));
                }}
                if (finalTranscript.trim()) {{
                  setTimeout(() => {{
                    const curSend =
                      chatRoot.querySelector('button[data-testid="stChatInputSubmitButton"]') ||
                      chatRoot.querySelector('button:last-of-type');
                    if (curSend && !curSend.disabled) curSend.click();
                  }}, 120);
                }}
              }};

              const resetMic = () => {{
                pWin.__vzRecActive = null;
                micBtn.style.color = '#94a3b8';
                micBtn.style.backgroundColor = 'transparent';
                textarea.placeholder = origPlaceholder;
              }};
              rec.onerror = () => {{
                resetMic();
                textarea.placeholder = 'Mic unavailable — press Win+H or type';
              }};
              rec.onend = resetMic;
              rec.start();
            }};

            sendBtn.parentElement.insertBefore(micBtn, sendBtn);
            return true;
          }}

          if (!attachMic()) {{
            let tries = 0;
            const timer = setInterval(() => {{
              tries += 1;
              if (attachMic() || tries > 20) clearInterval(timer);
            }}, 150);
          }}
        </script>
        """,
        height=0,
    )


def render_voice_widget(
    speak_text: str,
    lang_code: str,
    placeholder_label: str = "",
    auto_submit_chat: bool = False,
) -> None:
    """Render compact on-device browser Voice Input (SpeechRecognition) + Read Aloud (speechSynthesis)."""
    bcp47 = BCP47_BY_LANG.get(lang_code, "en-IN")
    text_js = json.dumps(speak_text[:1200])
    lang_js = json.dumps(bcp47)
    label_js = json.dumps(placeholder_label)
    auto_submit_js = "true" if auto_submit_chat else "false"
    listen_btn = (
        f'<button id="vz-speak" type="button" style="background:#1e293b;color:#e2e8f0;border:1px solid #38bdf8;border-radius:8px;padding:4px 10px;font-size:12px;cursor:pointer;">Listen ({html.escape(bcp47)})</button>'
        f'<button id="vz-stop" type="button" style="background:#1e293b;color:#cbd5e1;border:1px solid #475569;border-radius:8px;padding:4px 10px;font-size:12px;cursor:pointer;">Stop</button>'
        if speak_text.strip()
        else ""
    )
    auto_chk = (
        '<label style="font-size:11px;color:#94a3b8;display:inline-flex;align-items:center;gap:4px;cursor:pointer;">'
        '<input id="vz-autosend" type="checkbox" checked style="accent-color:#38bdf8;"/> Auto-send</label>'
        if auto_submit_chat
        else ""
    )
    components.html(
        f"""
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-family:system-ui,sans-serif;">
          <button id="vz-mic" type="button" style="background:#0f172a;color:#7dd3fc;border:1px solid #38bdf8;border-radius:8px;padding:4px 11px;font-size:12px;font-weight:600;cursor:pointer;">
            Speak ({html.escape(bcp47)})
          </button>
          {listen_btn}
          {auto_chk}
          <span id="vz-status" style="font-size:11px;color:#94a3b8;"></span>
        </div>
        <script>
          const textToRead = {text_js};
          const bcpLang = {lang_js};
          const targetAria = {label_js};
          const allowAutoSubmit = {auto_submit_js};
          const statusEl = document.getElementById("vz-status");
          let activeRec = null;

          const speakBtn = document.getElementById("vz-speak");
          if (speakBtn) {{
            speakBtn.onclick = () => {{
              if (!("speechSynthesis" in window)) {{
                statusEl.textContent = "Speech output unsupported in this browser.";
                return;
              }}
              window.speechSynthesis.cancel();
              const utter = new SpeechSynthesisUtterance(textToRead);
              utter.lang = bcpLang;
              utter.rate = 0.96;
              window.speechSynthesis.speak(utter);
              statusEl.textContent = "Speaking...";
              utter.onend = () => {{ statusEl.textContent = ""; }};
            }};
          }}

          const stopBtn = document.getElementById("vz-stop");
          if (stopBtn) {{
            stopBtn.onclick = () => {{
              if ("speechSynthesis" in window) window.speechSynthesis.cancel();
              statusEl.textContent = "";
            }};
          }}

          document.getElementById("vz-mic").onclick = () => {{
            const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
            if (!SR) {{
              statusEl.textContent = "Use Chrome/Edge or Win+H voice typing in the box below.";
              return;
            }}
            if (activeRec) {{
              activeRec.stop();
              return;
            }}
            const rec = new SR();
            activeRec = rec;
            rec.lang = bcpLang;
            rec.interimResults = true;
            rec.maxAlternatives = 1;
            statusEl.textContent = "Listening (" + bcpLang + ")...";
            let finalTranscript = "";

            rec.onresult = (ev) => {{
              let interim = "";
              for (let i = ev.resultIndex; i < ev.results.length; i++) {{
                const chunk = ev.results[i][0].transcript;
                if (ev.results[i].isFinal) {{
                  finalTranscript += chunk + " ";
                }} else {{
                  interim += chunk;
                }}
              }}
              const combined = (finalTranscript + interim).trim();
              statusEl.textContent = combined ? ("Heard: " + combined) : "Listening...";
              if (finalTranscript.trim()) {{
                try {{
                  const doc = window.parent.document;
                  const targetInput = targetAria
                    ? doc.querySelector('input[aria-label="' + targetAria + '"]')
                    : null;
                  const chatArea = doc.querySelector('[data-testid="stChatInput"] textarea') || doc.querySelector('textarea[data-testid="stChatInputTextArea"]');
                  const inp = targetInput || chatArea;
                  if (inp) {{
                    const proto = inp.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
                    const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
                    setter.call(inp, finalTranscript.trim());
                    inp.dispatchEvent(new Event("input", {{ bubbles: true }}));
                    inp.focus();
                    const autoChk = document.getElementById("vz-autosend");
                    if (allowAutoSubmit && !targetInput && (!autoChk || autoChk.checked)) {{
                      setTimeout(() => {{
                        const sendBtn = doc.querySelector('[data-testid="stChatInput"] button[data-testid="stChatInputSubmitButton"]') || doc.querySelector('[data-testid="stChatInput"] button');
                        if (sendBtn && !sendBtn.disabled) sendBtn.click();
                      }}, 120);
                    }}
                  }}
                }} catch (e) {{}}
              }}
            }};
            rec.onerror = (ev) => {{
              statusEl.textContent = "Mic unavailable (" + ev.error + "). Use Win+H or type.";
              activeRec = null;
            }};
            rec.onend = () => {{
              activeRec = null;
              if (statusEl.textContent.startsWith("Listening")) statusEl.textContent = "";
            }};
            rec.start();
          }};
        </script>
        """,
        height=38,
    )


def _apply_authenticated_user(user: UserProfile) -> None:
    """Load authenticated user preferences, chat history, roadmap, and checklist into session state."""
    st.session_state.auth_user = user
    st.session_state.checked_docs = dict(user.checked_docs or {})
    st.session_state.messages = list(user.chat_history or [])
    st.session_state.active_service_id = user.active_service_id
    st.session_state.active_subtype_id = user.active_subtype_id
    st.session_state.pending_prompt = None
    st.session_state.last_web_results = []
    st.session_state["ui_lang"] = user.preferred_lang if user.preferred_lang in LANGUAGE_BY_CODE else "ta"
    st.session_state["ui_state"] = user.preferred_state if user.preferred_state in INDIAN_STATES else "Not specified"
    st.session_state["life_event_select"] = user.life_event_id if user.life_event_id in LIFE_EVENTS else "turned_18"
    st.session_state["life_event_assets"] = [a for a in (user.household_assets or []) if a in HOUSEHOLD_ASSETS]
    st.session_state.last_saved_snapshot = (
        user.preferred_lang,
        user.preferred_state,
        tuple(sorted((k, bool(v)) for k, v in (user.checked_docs or {}).items() if v)),
        len(st.session_state.messages),
        user.active_service_id,
        user.active_subtype_id,
        st.session_state["life_event_select"],
        tuple(sorted(st.session_state["life_event_assets"])),
    )


def render_login_page(auth_store: LocalAuthStore) -> None:
    """Render centered Sign In / Create Account / Guest login page."""
    _, center_col, _ = st.columns([0.85, 1.35, 0.85])
    with center_col:
        with st.container(border=True):
            login_lang = st.selectbox(
                "Language / மொழி / भाषा",
                options=[lang.code for lang in SUPPORTED_LANGUAGES],
                index=0,
                format_func=lambda code: LANGUAGE_BY_CODE[code].label,
                key="login_lang_select",
            )
            ui = get_ui_strings(login_lang)
            auth_ui = get_auth_strings(login_lang)

            logo_44 = get_logo_html(48)
            st.markdown(
                f"""
                <div style="display:flex;align-items:center;gap:12px;margin:4px 0 6px 0;">
                    <div style="flex-shrink:0;line-height:0;">{logo_44}</div>
                    <div>
                        <h1 class="vz-title">{html.escape(ui["app_title"])}</h1>
                        <p class="vz-subtitle" style="margin-top:3px;">{html.escape(auth_ui["welcome"])}</p>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            tab_in, tab_up = st.tabs([auth_ui["sign_in_tab"], auth_ui["register_tab"]])

            with tab_in:
                with st.form("signin_form", clear_on_submit=False):
                    username = st.text_input(auth_ui["username"], key="login_user", placeholder="anant@example.com")
                    password = st.text_input(auth_ui["password"], type="password", key="login_pw")
                    submitted = st.form_submit_button(auth_ui["sign_in_btn"], type="primary", width="stretch")
                if submitted:
                    res = auth_store.authenticate_user(username, password)
                    if res.ok and res.user is not None:
                        _apply_authenticated_user(res.user)
                        st.rerun()
                    else:
                        st.error(res.message)

            with tab_up:
                with st.form("register_form", clear_on_submit=False):
                    full_name = st.text_input(auth_ui["full_name"], key="reg_name", placeholder="Anant Kumar")
                    reg_user = st.text_input(auth_ui["username"], key="reg_user", placeholder="anant@example.com")
                    reg_state = st.selectbox(ui["state_label"], options=INDIAN_STATES, index=0, key="reg_state")
                    reg_pw = st.text_input(auth_ui["password"], type="password", key="reg_pw")
                    reg_pw2 = st.text_input(auth_ui["confirm_password"], type="password", key="reg_pw2")
                    reg_submit = st.form_submit_button(auth_ui["register_btn"], type="primary", width="stretch")
                if reg_submit:
                    if reg_pw != reg_pw2:
                        st.error(auth_ui["pw_mismatch"])
                    else:
                        res = auth_store.register_user(
                            username=reg_user,
                            password=reg_pw,
                            full_name=full_name,
                            preferred_lang=login_lang,
                            preferred_state=reg_state,
                        )
                        if res.ok and res.user is not None:
                            _apply_authenticated_user(res.user)
                            st.rerun()
                        else:
                            st.error(res.message)

            st.divider()
            if st.button(auth_ui["guest_btn"], key="guest_continue_btn", width="stretch"):
                _apply_authenticated_user(
                    UserProfile(
                        username="guest",
                        full_name="Guest",
                        preferred_lang=login_lang,
                        preferred_state="Not specified",
                        checked_docs={},
                        is_guest=True,
                    )
                )
                st.rerun()


def main() -> None:
    st.set_page_config(
        page_title="Vazhikatti — India Gov Document AI Agent",
        page_icon=str(LOGO_PNG_PATH) if LOGO_PNG_PATH.exists() else ":material/description:",
        layout="wide",
        initial_sidebar_state="auto",
    )
    inject_custom_css()
    init_session_state()
    auth_store = load_auth_store()

    if st.session_state.auth_user is None:
        render_login_page(auth_store)
        return

    current_user: UserProfile = st.session_state.auth_user
    kb = load_kb()

    if "ui_lang" not in st.session_state:
        st.session_state["ui_lang"] = current_user.preferred_lang if current_user.preferred_lang in LANGUAGE_BY_CODE else "ta"
    if "ui_state" not in st.session_state:
        st.session_state["ui_state"] = current_user.preferred_state if current_user.preferred_state in INDIAN_STATES else "Not specified"

    # ---------------- SIDEBAR (Compact & Zero-Clutter) ----------------
    with st.sidebar:
        selected_lang = st.selectbox(
            "Language / மொழி / भाषा",
            options=[lang.code for lang in SUPPORTED_LANGUAGES],
            format_func=lambda code: LANGUAGE_BY_CODE[code].label,
            key="ui_lang",
        )
        last_user_text = next(
            (m["content"] for m in reversed(st.session_state.messages) if m.get("role") == "user" and isinstance(m.get("content"), str)),
            "",
        )
        ui = get_ui_strings(selected_lang, fallback_text=last_user_text)
        auth_ui = get_auth_strings(selected_lang)
        tk_ui = get_toolkit_strings(selected_lang)

        logo_34 = get_logo_html(36)
        st.markdown(
            f"""
            <div style="display:flex;align-items:center;gap:10px;margin:2px 0 6px 0;">
                <div style="flex-shrink:0;line-height:0;">{logo_34}</div>
                <div>
                    <div style="font-size:1.1rem;font-weight:700;color:#F8FAFC;line-height:1.2;">Vazhikatti</div>
                    <div style="font-size:0.78rem;color:#94A3B8;line-height:1.25;">{html.escape(ui["sidebar_subtitle"])}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        user_label = (
            html.escape(auth_ui["guest_mode"])
            if current_user.is_guest
            else f"{html.escape(auth_ui['signed_in_as'])}: <strong>{html.escape(current_user.full_name)}</strong>"
        )
        st.markdown(f"<small>{user_label}</small>", unsafe_allow_html=True)
        if st.button(auth_ui["sign_out_btn"], key="sign_out_btn", width="stretch"):
            st.session_state.auth_user = None
            st.session_state.messages = []
            st.session_state.active_service_id = None
            st.session_state.active_subtype_id = None
            st.session_state.checked_docs = {}
            st.session_state.pending_prompt = None
            st.session_state.last_web_results = []
            st.rerun()

        selected_state = st.selectbox(ui["state_label"], options=INDIAN_STATES, key="ui_state")
        user_state = None if selected_state == "Not specified" else selected_state

        use_age = st.checkbox(ui["age_filter_label"], value=False)
        user_age = st.number_input(ui["age_input_label"], min_value=1, max_value=110, value=25) if use_age else None

        provider_labels = {
            "ollama": "Local AI (Private on PC)",
            "offline": "Instant Verified Guide (Fastest)",
            "gemini": "Google Gemini (Cloud API)",
            "groq": "Groq (Fast Cloud API)",
        }
        default_provider = resolve_default_provider()

        api_key = ""
        base_url = get_config("OLLAMA_BASE_URL", "http://localhost:11434")
        model = ""
        engine_ok = True

        with st.expander(ui["engine_expander"], expanded=False):
            provider = st.selectbox(
                "Provider",
                options=list(provider_labels.keys()),
                index=list(provider_labels.keys()).index(default_provider),
                format_func=lambda k: provider_labels[k],
                key="ai_provider",
            )

            if provider == "ollama":
                base_url = st.text_input("Ollama URL", value=base_url)
                running, installed_models, _ = cached_ollama_status(base_url)
                default_ollama_model = get_config("OLLAMA_MODEL", "qwen2.5:3b")
                if running:
                    if installed_models:
                        idx = installed_models.index(default_ollama_model) if default_ollama_model in installed_models else 0
                        model = st.selectbox("Local Model", options=installed_models, index=idx)
                    else:
                        model = st.text_input("Local Model", value=default_ollama_model)
                        st.info("No local model pulled yet. Run: `ollama pull qwen2.5:3b`")
                        engine_ok = False
                else:
                    model = st.text_input("Local Model", value=default_ollama_model)
                    st.warning("Ollama is not reachable locally.")
                    engine_ok = False
            elif provider == "gemini":
                server_key = get_config("GEMINI_API_KEY", "")
                if server_key:
                    st.caption("Server Gemini key configured.")
                custom_key = st.text_input(
                    "Gemini API Key" if not server_key else "Custom Gemini Key (optional)",
                    value="",
                    type="password",
                )
                api_key = custom_key.strip() or server_key
                model = st.text_input("Gemini Model", value=get_config("GEMINI_MODEL", "gemini-2.5-flash"))
                engine_ok = bool(api_key)
            elif provider == "groq":
                server_key = get_config("GROQ_API_KEY", "")
                if server_key:
                    st.caption("Server Groq key configured.")
                custom_key = st.text_input(
                    "Groq API Key" if not server_key else "Custom Groq Key (optional)",
                    value="",
                    type="password",
                )
                api_key = custom_key.strip() or server_key
                model = st.text_input("Groq Model", value=get_config("GROQ_MODEL", "llama-3.3-70b-versatile"))
                engine_ok = bool(api_key)

            enable_web_search = st.toggle(
                "Live .gov.in Web Search",
                value=True,
                help="Searches official Indian government portals for unlisted schemes or latest rules.",
            )

        st.divider()
        if st.button(ui["new_chat"], icon=":material/refresh:", width="stretch"):
            st.session_state.messages = []
            st.session_state.active_service_id = None
            st.session_state.active_subtype_id = None
            st.session_state.checked_docs = {}
            st.session_state.pending_prompt = None
            st.session_state.last_web_results = []
            st.rerun()

    # ---------------- HERO HEADER ----------------
    if provider == "offline":
        engine_pill = '<span class="vz-pill">Instant Verified Guide</span>'
    elif engine_ok:
        label = "Private Local AI" if provider == "ollama" else provider.title()
        engine_pill = f'<span class="vz-pill vz-pill--ok">{html.escape(label)}</span>'
    else:
        engine_pill = f'<span class="vz-pill vz-pill--warn">{html.escape(provider.title())} (Setup Needed)</span>'

    web_pill = (
        '<span class="vz-pill">Live .gov.in Verified</span>'
        if enable_web_search
        else '<span class="vz-pill">Offline Ready</span>'
    )
    logo_40 = get_logo_html(44)
    st.markdown(
        f"""
        <div class="vz-hero">
            <div style="display:flex;align-items:center;gap:12px;">
                <div style="flex-shrink:0;line-height:0;">{logo_40}</div>
                <div>
                    <h1 class="vz-title">{html.escape(ui["app_title"])}</h1>
                    <p class="vz-subtitle">{html.escape(ui["app_subtitle"])}</p>
                </div>
            </div>
            <div class="vz-pill-row">{engine_pill}{web_pill}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ---------------- MAIN WORKSPACE ----------------
    # Resolve pending/submitted prompt upfront so starter chips hide immediately during streaming
    user_input = st.chat_input(ui["chat_placeholder"])
    inject_chat_mic_button(selected_lang)
    raw_prompt = user_input or st.session_state.pending_prompt
    prompt_to_run = raw_prompt.strip() if raw_prompt and raw_prompt.strip() else ""

    chat_col, checklist_col = st.columns([1.18, 1.0], gap="medium")

    # Right column: Independently scrollable 4-tab Citizen Workbench Card
    with checklist_col:
        with st.container(height=395, border=True):
            tab_check, tab_path, tab_preflight, tab_rescue = st.tabs(
                [
                    ui["tab_checklist"],
                    ui["tab_unblocker"],
                    ui["tab_preflight"],
                    ui["tab_rescue"],
                ]
            )

            # -------- TAB 1: Interactive Checklist + State Overlay + Pre-Fill Pack --------
            with tab_check:
                state_overlay = get_state_overlay(user_state, lang=selected_lang)
                if state_overlay:
                    st.markdown(
                        f"""
                        <div class="vz-meta-box">
                            <strong>{html.escape(user_state or '')} — {html.escape(state_overlay['edistrict_name'])}</strong><br/>
                            <small><strong>{html.escape(tk_ui['officers_label'])}</strong> {html.escape(state_overlay['verifying_chain'])}<br/>
                            <strong>{html.escape(tk_ui['portal_label'])}</strong> <a href="{html.escape(state_overlay['edistrict_url'])}" target="_blank">{html.escape(state_overlay['edistrict_url'])}</a><br/>
                            {html.escape(state_overlay['fee_note'])}</small>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

                active_service = kb.get_service(st.session_state.active_service_id)

                if active_service is None:
                    if st.session_state.last_web_results:
                        st.caption(tk_ui["live_web_refs"])
                        for res in st.session_state.last_web_results:
                            st.markdown(f"- **[{res['title']}]({res['url']})**  \n  {res['snippet']}")
                    else:
                        st.caption(ui["checklist_empty"])
                        st.markdown(f'<div class="vz-section-label">{html.escape(ui["supported_services"])}</div>', unsafe_allow_html=True)
                        svc_cols = st.columns(2, gap="small")
                        for idx, svc in enumerate(kb.list_services()):
                            short_label = ui["service_labels"].get(svc["id"], SHORT_SERVICE_LABELS.get(svc["id"], svc["name"]))
                            if svc_cols[idx % 2].button(short_label, key=f"quick_{svc['id']}", width="stretch"):
                                st.session_state.active_service_id = svc["id"]
                                st.session_state.active_subtype_id = None
                                st.session_state.pending_prompt = f"What documents and steps are needed for {svc['name']}?"
                                st.rerun()
                else:
                    st.markdown(f"**{active_service['name']}**")
                    st.caption(f"{ui['last_verified']}: {active_service.get('last_verified', 'N/A')}")
                    act_left, act_right = st.columns([1.0, 1.0], gap="small")
                    with act_left:
                        if st.button(ui["all_services_btn"], key="back_to_services", width="stretch"):
                            st.session_state.active_service_id = None
                            st.session_state.active_subtype_id = None
                            st.rerun()
                    with act_right:
                        st.link_button(
                            ui["official_portal"],
                            active_service["official_url"],
                            icon=":material/open_in_new:",
                            width="stretch",
                        )

                    subtypes = active_service.get("subtypes", [])
                    subtype_ids = [s["id"] for s in subtypes]
                    subtype_names = {s["id"]: s["name"] for s in subtypes}

                    if not subtype_ids:
                        st.warning("No categories available for this service.")
                    else:
                        current_sub_id = st.session_state.active_subtype_id
                        if current_sub_id not in subtype_ids:
                            current_sub_id = subtype_ids[0]

                        chosen_sub_id = st.selectbox(
                            ui["category_label"],
                            options=subtype_ids,
                            index=subtype_ids.index(current_sub_id),
                            format_func=lambda sid: subtype_names[sid],
                            key=f"sub_select_{active_service['id']}",
                        )
                        st.session_state.active_subtype_id = chosen_sub_id

                        subtype, docs = kb.get_documents_for_context(active_service, subtype_id=chosen_sub_id, age=user_age)

                        elig = html.escape(str(subtype.get("eligibility", "See portal")))
                        fees = html.escape(str(subtype.get("fees", "See portal")))
                        st.markdown(
                            f"""
                            <div class="vz-meta-box">
                                <strong>{html.escape(ui['eligibility'])}:</strong> {elig}<br/>
                                <strong>{html.escape(ui['fees'])}:</strong> {fees}
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

                        for doc in docs:
                            doc_key = f"{active_service['id']}:{chosen_sub_id}:{doc['id']}"
                            if doc_key in st.session_state.pending_checkbox_sync:
                                synced_val = bool(st.session_state.pending_checkbox_sync.pop(doc_key))
                                st.session_state.checked_docs[doc_key] = synced_val
                                st.session_state[f"chk_{doc_key}"] = synced_val

                        applicable_docs = [d for d in docs if d.get("required") and d.get("applicable_for_user", True)]
                        applicable_count = len(applicable_docs)
                        ready_count = sum(
                            1
                            for d in applicable_docs
                            if st.session_state.checked_docs.get(f"{active_service['id']}:{chosen_sub_id}:{d['id']}", False)
                        )
                        if applicable_count > 0:
                            st.progress(
                                ready_count / applicable_count,
                                text=tk_ui["docs_ready_progress"].format(ready=ready_count, total=applicable_count),
                            )

                        for doc in docs:
                            doc_key = f"{active_service['id']}:{chosen_sub_id}:{doc['id']}"
                            chk_widget_key = f"chk_{doc_key}"

                            is_applicable = doc.get("applicable_for_user", True)

                            badge = ui["mandatory_badge"] if doc.get("required") else ui["conditional_badge"]
                            if not is_applicable:
                                badge = ui["not_needed_age"]

                            checked = st.checkbox(
                                f"{doc['name']} ({badge})",
                                value=st.session_state.checked_docs.get(doc_key, False),
                                key=chk_widget_key,
                            )
                            st.session_state.checked_docs[doc_key] = checked

                            with st.expander(ui["alternatives"]):
                                if doc.get("condition"):
                                    st.caption(f"{tk_ui['condition_label']} {doc['condition']}")
                                for opt in doc.get("accepted_options", []):
                                    st.markdown(f"- {opt}")
                                if doc.get("notes"):
                                    st.info(doc["notes"])

                        with st.expander(ui["steps"]):
                            for idx, step in enumerate(subtype.get("steps", []), 1):
                                st.markdown(f"{idx}. {step}")

                        with st.expander(ui["voice_title"], expanded=False):
                            missing_docs = [
                                d["name"]
                                for d in docs
                                if d.get("applicable_for_user", True)
                                and not st.session_state.checked_docs.get(f"{active_service['id']}:{chosen_sub_id}:{d['id']}", False)
                            ]
                            speak_summary = (
                                f"{active_service['name']}. Missing documents: {', '.join(missing_docs)}"
                                if missing_docs
                                else f"All required documents for {active_service['name']} are ready."
                            )
                            voice_label = tk_ui["voice_label"]
                            render_voice_widget(speak_summary, selected_lang, placeholder_label=voice_label)
                            voice_cmd = st.text_input(
                                voice_label,
                                key=f"voice_cmd_{active_service['id']}_{chosen_sub_id}",
                                placeholder=tk_ui["voice_placeholder"],
                            )
                            if st.button(ui["auto_tick_btn"], key=f"voice_apply_{active_service['id']}", width="stretch"):
                                temp_checked = dict(st.session_state.checked_docs)
                                res = apply_voice_command_to_checklist(
                                    voice_cmd,
                                    docs=docs,
                                    service_id=active_service["id"],
                                    subtype_id=chosen_sub_id,
                                    checked_map=temp_checked,
                                )
                                if res["updated"]:
                                    for d_key, d_val in temp_checked.items():
                                        if st.session_state.checked_docs.get(d_key) != d_val:
                                            st.session_state.pending_checkbox_sync[d_key] = d_val
                                    st.rerun()
                                else:
                                    st.info(tk_ui["voice_hint"])

                        pack_html = build_printable_pack_html(
                            service=active_service,
                            subtype=subtype,
                            docs=docs,
                            checked_map=st.session_state.checked_docs,
                            state=user_state,
                            age=user_age,
                            ui=dict(ui),
                        )
                        st.download_button(
                            ui["download_pack"],
                            data=pack_html.encode("utf-8"),
                            file_name=f"{active_service['id']}_{chosen_sub_id}_pack.html",
                            mime="text/html",
                            icon=":material/download:",
                            width="stretch",
                        )

            # -------- TAB 2: Life-Event Family Orchestrator & Missing Doc Unblocker --------
            with tab_path:
                planner_mode = st.radio(
                    "Planner Mode",
                    [tk_ui["mode_roadmap"], tk_ui["mode_unblocker"]],
                    horizontal=True,
                    label_visibility="collapsed",
                    key="planner_mode_radio",
                )
                if planner_mode == tk_ui["mode_roadmap"]:
                    st.markdown(f"**{tk_ui['roadmap_title']}**")
                    st.caption(tk_ui["roadmap_caption"])
                    event_id = st.selectbox(
                        tk_ui["life_event_label"],
                        options=list(LIFE_EVENTS.keys()),
                        format_func=lambda k: get_localized_label(LOCALIZED_LIFE_EVENT_TITLES, selected_lang, k, LIFE_EVENTS[k]["title"]),
                        key="life_event_select",
                    )
                    owned_assets = st.multiselect(
                        tk_ui["household_assets_label"],
                        options=list(HOUSEHOLD_ASSETS.keys()),
                        format_func=lambda k: get_localized_label(LOCALIZED_HOUSEHOLD_ASSETS, selected_lang, k, HOUSEHOLD_ASSETS[k]),
                        key="life_event_assets",
                    )
                    roadmap = build_life_event_roadmap(event_id, set(owned_assets), state=user_state, lang=selected_lang)
                    st.info(
                        tk_ui["roadmap_ready_summary"].format(ready=roadmap["ready_now"], fee=roadmap["total_fee_inr"])
                    )
                    for idx, step in enumerate(roadmap["steps"], 1):
                        badge = (
                            tk_ui["badge_done"]
                            if step["status"] == "done"
                            else (tk_ui["badge_ready"] if step["status"] == "ready" else tk_ui["badge_wait"])
                        )
                        req_txt = (
                            f"  \n{tk_ui['need_first_label']} {', '.join(step['missing_reqs'])}"
                            if step["missing_reqs"]
                            else ""
                        )
                        st.markdown(
                            f"**{idx}. [{badge}] {step['day']} — {step['title']}**  \n"
                            f"{tk_ui['owner_label']} *{step['owner']}* · `{step['portal']}` · ₹{step['fee_inr']}{req_txt}  \n"
                            f"<small>{html.escape(step['note'])}</small>",
                            unsafe_allow_html=True,
                        )
                    if st.button(tk_ui["send_roadmap_btn"], key="send_roadmap_chat", width="stretch"):
                        steps_text = "; ".join(f"{s['day']}: {s['title']} ({s['portal']})" for s in roadmap["steps"])
                        st.session_state.pending_prompt = (
                            f"Explain this family roadmap for '{roadmap['event_title']}' step-by-step: {steps_text}"
                        )
                        st.rerun()
                else:
                    st.markdown(f"**{tk_ui['unblocker_title']}**")
                    st.caption(tk_ui["unblocker_caption"])
                    target_id = st.selectbox(
                        tk_ui["target_label"],
                        options=list(TARGET_SERVICES.keys()),
                        format_func=lambda k: get_localized_label(LOCALIZED_TARGET_SERVICES, selected_lang, k, TARGET_SERVICES[k]),
                        key="unblocker_target",
                    )
                    owned_ids = st.multiselect(
                        tk_ui["owned_label"],
                        options=list(OWNABLE_DOCS.keys()),
                        format_func=lambda k: get_localized_label(LOCALIZED_OWNABLE_DOCS, selected_lang, k, OWNABLE_DOCS[k]),
                        key="unblocker_owned",
                    )
                    plan = solve_unlock_path(set(owned_ids), target_id, state=user_state, lang=selected_lang)
                    if plan["status"] == "already_held":
                        st.success(plan["summary"])
                    elif plan["status"] in ("direct", "unlocked_chain"):
                        st.success(plan["summary"])
                        for idx, step in enumerate(plan["steps"], 1):
                            st.markdown(
                                f"**{tk_ui['step_label']} {idx}: {step.title}**  \n"
                                f"`{step.portal}` · {step.cost_and_time}  \n"
                                f"*{step.tip}*"
                            )
                        if st.button(tk_ui["explain_path_btn"], key="explain_unlock_path", width="stretch"):
                            step_summary = "; ".join(f"{i}. {s.title} ({s.portal})" for i, s in enumerate(plan["steps"], 1))
                            st.session_state.pending_prompt = (
                                f"Explain step-by-step how I can get {TARGET_SERVICES[target_id]} using this path: {step_summary}"
                            )
                            st.rerun()
                    else:
                        st.warning(plan["summary"])
                        for hint in plan["missing_hints"]:
                            st.markdown(f"- {tk_ui['need_any_label']} **{hint}**")

            # -------- TAB 3: Sarkari Scam Shield & Local Pre-Flight Check --------
            with tab_preflight:
                shield_mode = st.radio(
                    "Shield Mode",
                    [tk_ui["mode_scam"], tk_ui["mode_preflight"]],
                    horizontal=True,
                    label_visibility="collapsed",
                    key="shield_mode_radio",
                )
                if shield_mode == tk_ui["mode_scam"]:
                    st.markdown(f"**{tk_ui['scam_title']}**")
                    st.caption(tk_ui["scam_caption"])
                    suspect_text = st.text_area(
                        tk_ui["scam_input_label"],
                        key="scam_text",
                        height=76,
                        placeholder=tk_ui["scam_placeholder"],
                    )
                    claimed_svc = st.selectbox(
                        tk_ui["claimed_service_label"],
                        options=[""] + list(OFFICIAL_SERVICE_INFO.keys()),
                        format_func=lambda k: tk_ui["general_service"] if not k else ui["service_labels"].get(k, OFFICIAL_SERVICE_INFO[k]["name"]),
                        key="scam_service",
                    )
                    quoted_fee = st.number_input(tk_ui["quoted_fee_label"], min_value=0, max_value=100000, value=0, step=50, key="scam_fee")
                    if suspect_text.strip() or quoted_fee > 0:
                        verdict = verify_portal_or_message(
                            suspect_text,
                            service_id=claimed_svc or None,
                            quoted_fee_inr=int(quoted_fee) if quoted_fee > 0 else None,
                            lang=selected_lang,
                        )
                        if verdict["risk"] == "scam":
                            st.error(tk_ui["verdict_scam"])
                        elif verdict["risk"] == "overcharge":
                            st.warning(tk_ui["verdict_overcharge"])
                        elif verdict["risk"] == "caution":
                            st.warning(tk_ui["verdict_caution"])
                        else:
                            st.success(tk_ui["verdict_safe"])

                        for finding in verdict["findings"]:
                            st.markdown(f"- {finding}")
                        if verdict["recommended_portal"]:
                            rec = verdict["recommended_portal"]
                            rec_label = ui["service_labels"].get(claimed_svc, rec["name"]) if claimed_svc else rec["name"]
                            st.link_button(
                                f"{tk_ui['use_official_btn']}: {rec_label}",
                                rec["url"],
                                icon=":material/verified_user:",
                                width="stretch",
                            )
                else:
                    st.markdown(f"**{tk_ui['preflight_title']}**")
                    st.caption(tk_ui["preflight_caption"])

                    with st.expander(tk_ui["mismatch_section"], expanded=True):
                        c1, c2 = st.columns(2)
                        n1 = c1.text_input(tk_ui["pf_name1"], key="pf_n1", placeholder="Karthik S")
                        d1 = c2.text_input(tk_ui["pf_dob1"], key="pf_d1", placeholder="15/08/2001 or 2001")
                        n2 = c1.text_input(tk_ui["pf_name2"], key="pf_n2", placeholder="S. Karthik")
                        d2 = c2.text_input(tk_ui["pf_dob2"], key="pf_d2", placeholder="15-08-2001")
                        if any((n1.strip(), d1.strip(), n2.strip(), d2.strip())):
                            report = analyze_identity_mismatch(n1, d1, n2, d2, lang=selected_lang)
                            if not report["issues"]:
                                st.success(tk_ui["pf_no_mismatch"])
                            else:
                                for issue in report["issues"]:
                                    box_fn = st.error if issue["severity"] == "high" else st.warning
                                    box_fn(f"**{issue['title']}**: {issue['detail']}\n\n*{tk_ui['pf_fix_label']}* {issue['fix']}")

                    with st.expander(tk_ui["photo_section"], expanded=False):
                        preset_id = st.selectbox(
                            tk_ui["pf_preset_label"],
                            options=list(PORTAL_UPLOAD_PRESETS.keys()),
                            format_func=lambda k: get_localized_upload_preset_label(k, selected_lang),
                            key="pf_preset",
                        )
                        uploaded = st.file_uploader(
                            tk_ui["pf_upload_label"],
                            type=["jpg", "jpeg", "png", "webp"],
                            key="pf_upload",
                        )
                        if uploaded is not None:
                            try:
                                opt = check_and_optimize_upload(uploaded.getvalue(), preset_id)
                                st.caption(
                                    f"Original: {opt['orig_format']} {opt['orig_dims'][0]}×{opt['orig_dims'][1]} ({opt['orig_kb']} KB) | "
                                    f"Limit: <= {opt['max_kb']} KB"
                                )
                                if opt["passes_original"]:
                                    st.success(tk_ui["pf_original_ok"])
                                else:
                                    st.info(
                                        f"Resized locally to {opt['optimized_dims'][0]}×{opt['optimized_dims'][1]} JPEG ({opt['optimized_kb']} KB)."
                                    )
                                st.download_button(
                                    tk_ui["pf_download_btn"].format(kb=opt["optimized_kb"]),
                                    data=opt["optimized_bytes"],
                                    file_name=f"{preset_id}_ready.jpg",
                                    mime="image/jpeg",
                                    width="stretch",
                                )
                            except Exception as exc:
                                st.error(f"Could not read image: {exc}")

            # -------- TAB 4: Stuck / Rejection Rescue Workflows --------
            with tab_rescue:
                st.markdown(f"**{tk_ui['rescue_title']}**")
                scenario_id = st.selectbox(
                    tk_ui["rescue_select"],
                    options=list(RESCUE_PLAYBOOKS.keys()),
                    format_func=lambda k: get_localized_label(LOCALIZED_RESCUE_TITLES, selected_lang, k, RESCUE_PLAYBOOKS[k]["title"]),
                    key="rescue_select",
                )
                pb = get_localized_rescue_playbook(scenario_id, lang=selected_lang)
                st.caption(f"**{tk_ui['rescue_cause']}** {pb['cause']}")
                for idx, step in enumerate(pb["steps"], 1):
                    st.markdown(f"{idx}. {step}")
                st.info(f"**{tk_ui['rescue_escalation']}** {pb['escalation']}")
                if st.button(tk_ui["ask_rescue_btn"], key="ask_rescue_ai", width="stretch"):
                    st.session_state.pending_prompt = f"My application is stuck: {pb['title']}. What exact documents and steps do I need to fix it?"
                    st.rerun()

    # Left column: Independently scrollable Conversation & Prompt Starters
    with chat_col:
        st.markdown(f"**{ui['chat_header']}**")
        chat_box = st.container(height=360, border=True, autoscroll=True)
        with chat_box:
            if not st.session_state.messages and not prompt_to_run:
                st.markdown(f'<div class="vz-section-label">{html.escape(ui["try_asking"])}</div>', unsafe_allow_html=True)
                for idx, prompt_text in enumerate(ui["starters"]):
                    if st.button(prompt_text, key=f"starter_{idx}", width="stretch"):
                        st.session_state.pending_prompt = prompt_text
                        st.rerun()

            for idx, msg in enumerate(st.session_state.messages):
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])
                    if msg.get("sources"):
                        with st.expander(f"Live .gov.in Sources ({len(msg['sources'])})"):
                            for src in msg["sources"]:
                                st.markdown(f"- [{src['title']}]({src['url']})")
                    if msg.get("meta"):
                        st.caption(msg["meta"])
                    if msg["role"] == "assistant" and idx == len(st.session_state.messages) - 1:
                        render_voice_widget(str(msg["content"]), selected_lang)

            if st.session_state.messages and st.session_state.active_service_id and not prompt_to_run:
                followups = [
                    ("missing", ui["followup_missing"]),
                    ("fees", ui["followup_fees"]),
                    ("steps", ui["followup_steps"]),
                ]
                for f_key, f_text in followups:
                    if st.button(f_text, key=f"followup_{f_key}", width="stretch"):
                        st.session_state.pending_prompt = f_text
                        st.rerun()

    if prompt_to_run:
        st.session_state.pending_prompt = None
        st.session_state.messages.append({"role": "user", "content": prompt_to_run})

        with chat_box:
            with st.chat_message("user"):
                st.markdown(prompt_to_run)

            llm_client = create_llm_client(
                provider=provider,
                model=model or None,
                api_key=api_key or None,
                base_url=base_url,
            )
            agent = GovDocAgent(
                kb=kb,
                llm_client=llm_client,
                provider_name=provider,
                enable_web_search=enable_web_search,
            )

            with st.chat_message("assistant"):
                with st.status("Finding verified documents & official portal rules...", expanded=False) as status:
                    handle = agent.prepare_stream(
                        user_message=prompt_to_run,
                        history=st.session_state.messages[:-1],
                        active_service_id=st.session_state.active_service_id,
                        active_subtype_id=st.session_state.active_subtype_id,
                        state=user_state,
                        age=user_age,
                        language=selected_lang,
                    )
                    status_label = "Preparing your guide..."
                    if handle.web_results:
                        status_label = f"Verified {len(handle.web_results)} official portal link(s)."
                    status.update(label=status_label, state="complete")

                full_reply = st.write_stream(handle.stream())
                full_reply_text = (
                    full_reply
                    if isinstance(full_reply, str)
                    else "".join(str(part) for part in full_reply)
                )

                sources_dicts = [
                    {"title": r.title, "url": r.url, "snippet": r.snippet}
                    for r in handle.web_results
                ]
                if sources_dicts:
                    with st.expander(f"Live .gov.in Sources ({len(sources_dicts)})"):
                        for src in sources_dicts:
                            st.markdown(f"- [{src['title']}]({src['url']})")

                friendly_modes = {
                    "ollama": "Private Local AI",
                    "gemini": "Google Gemini",
                    "groq": "Groq AI",
                    "offline": "Instant Verified Guide",
                    "offline + web": "Verified Guide + Live .gov.in",
                    "offline (fallback)": "Instant Verified Guide",
                }
                meta_parts = [friendly_modes.get(handle.mode_used, handle.mode_used)]
                if handle.warning:
                    meta_parts.append(handle.warning)
                meta_text = " | ".join(meta_parts)
                st.caption(meta_text)

        st.session_state.active_service_id = handle.service_id
        st.session_state.active_subtype_id = handle.subtype_id
        st.session_state.last_web_results = sources_dicts
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": full_reply_text,
                "sources": sources_dicts,
                "meta": meta_text,
            }
        )
        if not current_user.is_guest:
            cur_event = st.session_state.get("life_event_select", "turned_18")
            cur_assets = list(st.session_state.get("life_event_assets", []))
            auth_store.save_user_state(
                current_user.username,
                preferred_lang=selected_lang,
                preferred_state=selected_state,
                checked_docs=st.session_state.checked_docs,
                chat_history=st.session_state.messages,
                active_service_id=st.session_state.active_service_id,
                active_subtype_id=st.session_state.active_subtype_id,
                life_event_id=cur_event,
                household_assets=cur_assets,
            )
        st.rerun()

    if not current_user.is_guest:
        cur_event = st.session_state.get("life_event_select", "turned_18")
        cur_assets = list(st.session_state.get("life_event_assets", []))
        snapshot = (
            selected_lang,
            selected_state,
            tuple(sorted((k, bool(v)) for k, v in st.session_state.checked_docs.items() if v)),
            len(st.session_state.messages),
            st.session_state.active_service_id,
            st.session_state.active_subtype_id,
            cur_event,
            tuple(sorted(cur_assets)),
        )
        if snapshot != st.session_state.last_saved_snapshot:
            auth_store.save_user_state(
                current_user.username,
                preferred_lang=selected_lang,
                preferred_state=selected_state,
                checked_docs=st.session_state.checked_docs,
                chat_history=st.session_state.messages,
                active_service_id=st.session_state.active_service_id,
                active_subtype_id=st.session_state.active_subtype_id,
                life_event_id=cur_event,
                household_assets=cur_assets,
            )
            st.session_state.last_saved_snapshot = snapshot


if __name__ == "__main__":
    main()
