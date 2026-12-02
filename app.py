"""Streamlit UI for Vazhikatti — Real-Time Local India Government Services & Document AI Agent."""

from __future__ import annotations

import os
from dotenv import load_dotenv
import streamlit as st

from src.agent import GovDocAgent
from src.i18n import LANGUAGE_BY_CODE, SUPPORTED_LANGUAGES, get_ui_strings
from src.knowledge_base import KnowledgeBase
from src.llm_provider import OllamaProvider, create_llm_client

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


@st.cache_resource
def load_kb() -> KnowledgeBase:
    return KnowledgeBase()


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
        "messages": [],
        "active_service_id": None,
        "active_subtype_id": None,
        "checked_docs": {},
        "pending_prompt": None,
        "last_web_results": [],
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def main() -> None:
    st.set_page_config(
        page_title="Vazhikatti — India Gov Document AI Agent",
        page_icon="🇮🇳",
        layout="wide",
        initial_sidebar_state="auto",
    )
    init_session_state()
    kb = load_kb()

    # ---------------- SIDEBAR ----------------
    with st.sidebar:
        st.title("🇮🇳 Vazhikatti AI")
        st.caption("Real-time India Government Document Assistant")

        st.subheader("1. AI Engine")
        provider_labels = {
            "ollama": "Ollama (Local & Free LLM)",
            "offline": "Offline Smart Guide (No LLM)",
            "gemini": "Google Gemini (Free API Key)",
            "groq": "Groq (Free API Key)",
        }
        default_provider = resolve_default_provider()

        provider = st.selectbox(
            "Select Provider",
            options=list(provider_labels.keys()),
            index=list(provider_labels.keys()).index(default_provider),
            format_func=lambda k: provider_labels[k],
        )

        api_key = ""
        base_url = get_config("OLLAMA_BASE_URL", "http://localhost:11434")
        model = ""

        if provider == "ollama":
            base_url = st.text_input("Ollama URL", value=base_url)
            running, installed_models, _ = OllamaProvider.check_status(base_url)
            default_ollama_model = get_config("OLLAMA_MODEL", "qwen2.5:3b")
            if running:
                st.success(f"Ollama Connected ({len(installed_models)} model(s) ready)")
                if installed_models:
                    idx = installed_models.index(default_ollama_model) if default_ollama_model in installed_models else 0
                    model = st.selectbox("Local Model", options=installed_models, index=idx)
                else:
                    model = st.text_input("Local Model", value=default_ollama_model)
                    st.info("No local model pulled yet. Run: `ollama pull qwen2.5:3b`")
            else:
                model = st.text_input("Local Model", value=default_ollama_model)
                st.warning("Ollama is only available when running locally. Choose Gemini/Groq for cloud deployment.")
        elif provider == "gemini":
            server_key = get_config("GEMINI_API_KEY", "")
            if server_key:
                st.success("Gemini API key configured on server")
            custom_key = st.text_input(
                "Gemini API Key" if not server_key else "Use your own Gemini key (optional)",
                value="",
                type="password",
            )
            api_key = custom_key.strip() or server_key
            model = st.text_input("Gemini Model", value=get_config("GEMINI_MODEL", "gemini-2.5-flash"))
        elif provider == "groq":
            server_key = get_config("GROQ_API_KEY", "")
            if server_key:
                st.success("Groq API key configured on server")
            custom_key = st.text_input(
                "Groq API Key" if not server_key else "Use your own Groq key (optional)",
                value="",
                type="password",
            )
            api_key = custom_key.strip() or server_key
            model = st.text_input("Groq Model", value=get_config("GROQ_MODEL", "llama-3.3-70b-versatile"))

        enable_web_search = st.toggle(
            "Live .gov.in Web Search",
            value=True,
            help="Searches official Indian government sites for any service outside the built-in checklist or latest rules.",
        )

        st.divider()
        st.subheader("2. Language & Context")
        selected_lang = st.selectbox(
            "Language / भाषा / மொழி",
            options=[lang.code for lang in SUPPORTED_LANGUAGES],
            index=0,
            format_func=lambda code: LANGUAGE_BY_CODE[code].label,
        )
        ui = get_ui_strings(selected_lang)

        selected_state = st.selectbox("State / UT", options=INDIAN_STATES, index=0)
        user_state = None if selected_state == "Not specified" else selected_state

        use_age = st.checkbox("Filter by applicant age", value=False)
        user_age = st.number_input("Applicant Age", min_value=1, max_value=110, value=25) if use_age else None

        st.divider()
        st.subheader("3. Quick Services")
        for svc in kb.list_services():
            if st.button(svc["name"], key=f"quick_{svc['id']}", width="stretch"):
                st.session_state.active_service_id = svc["id"]
                st.session_state.active_subtype_id = None
                st.session_state.pending_prompt = f"What documents and steps are needed for {svc['name']}?"
                st.rerun()

        st.divider()
        if st.button("Reset Conversation", width="stretch"):
            st.session_state.messages = []
            st.session_state.active_service_id = None
            st.session_state.active_subtype_id = None
            st.session_state.checked_docs = {}
            st.session_state.pending_prompt = None
            st.session_state.last_web_results = []
            st.rerun()

    # ---------------- MAIN AREA ----------------
    st.markdown(f"## 🇮🇳 {ui['app_title']}")
    st.caption(str(ui["app_subtitle"]))

    chat_col, checklist_col = st.columns([1.35, 1.0], gap="large")

    # Right column: Interactive Document Checklist or Live Web Sources
    with checklist_col:
        st.subheader(f"📋 {ui['checklist_header']}")
        active_service = kb.get_service(st.session_state.active_service_id)

        if active_service is None:
            if st.session_state.last_web_results:
                st.info("Showing live official web references for your query:")
                for res in st.session_state.last_web_results:
                    st.markdown(f"- **[{res['title']}]({res['url']})**  \n  {res['snippet']}")
            else:
                st.info(str(ui["checklist_empty"]))
                for svc in kb.list_services():
                    st.markdown(f"- **{svc['name']}** — [{svc['portal_name']}]({svc['official_url']})")
        else:
            st.markdown(f"### {active_service['name']}")
            st.markdown(
                f"{ui['official_portal']}: [{active_service['portal_name']}]({active_service['official_url']})  \n"
                f"*{ui['last_verified']}: {active_service.get('last_verified', 'N/A')}*"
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

                st.markdown(f"**{ui['eligibility']}:** {subtype.get('eligibility', 'See portal')}")
                st.markdown(f"**{ui['fees']}:** {subtype.get('fees', 'See portal')}")
                st.divider()

                ready_count = 0
                applicable_count = 0
                for doc in docs:
                    doc_key = f"{active_service['id']}:{chosen_sub_id}:{doc['id']}"
                    is_applicable = doc.get("applicable_for_user", True)
                    if doc.get("required") and is_applicable:
                        applicable_count += 1

                    badge = "Mandatory" if doc.get("required") else "Conditional"
                    if not is_applicable:
                        badge = "Not needed for age"

                    checked = st.checkbox(
                        f"{doc['name']} ({badge})",
                        value=st.session_state.checked_docs.get(doc_key, False),
                        key=f"chk_{doc_key}",
                    )
                    st.session_state.checked_docs[doc_key] = checked
                    if checked and doc.get("required") and is_applicable:
                        ready_count += 1

                    with st.expander(ui["alternatives"]):
                        if doc.get("condition"):
                            st.caption(f"Condition: {doc['condition']}")
                        for opt in doc.get("accepted_options", []):
                            st.markdown(f"- {opt}")
                        if doc.get("notes"):
                            st.info(doc["notes"])

                if applicable_count > 0:
                    st.progress(ready_count / applicable_count, text=f"{ready_count} / {applicable_count} mandatory documents ready")

                with st.expander(ui["steps"]):
                    for idx, step in enumerate(subtype.get("steps", []), 1):
                        st.markdown(f"{idx}. {step}")

    # Left column: Real-time streaming chat
    with chat_col:
        st.subheader(f"💬 {ui['chat_header']}")
        if not st.session_state.messages:
            st.markdown(f"**{ui['try_asking']}**")
            starters = ui["starters"]
            cols = st.columns(2)
            for idx, prompt_text in enumerate(starters):
                if cols[idx % 2].button(prompt_text, key=f"starter_{idx}", width="stretch"):
                    st.session_state.pending_prompt = prompt_text
                    st.rerun()

        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                if msg.get("sources"):
                    with st.expander(f"Live .gov.in Sources ({len(msg['sources'])})"):
                        for src in msg["sources"]:
                            st.markdown(f"- [{src['title']}]({src['url']})")
                if msg.get("meta"):
                    st.caption(msg["meta"])

        user_input = st.chat_input(ui["chat_placeholder"])
        prompt_to_run = user_input or st.session_state.pending_prompt
        if prompt_to_run and prompt_to_run.strip():
            prompt_to_run = prompt_to_run.strip()
            st.session_state.pending_prompt = None
            st.session_state.messages.append({"role": "user", "content": prompt_to_run})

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
                with st.status("Checking verified rules & live portals...", expanded=False) as status:
                    handle = agent.prepare_stream(
                        user_message=prompt_to_run,
                        history=st.session_state.messages[:-1],
                        active_service_id=st.session_state.active_service_id,
                        active_subtype_id=st.session_state.active_subtype_id,
                        state=user_state,
                        age=user_age,
                        language=selected_lang,
                    )
                    status_label = "Generating real-time answer..."
                    if handle.web_results:
                        status_label = f"Found {len(handle.web_results)} live web result(s). Generating answer..."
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

                meta_parts = [f"Mode: {handle.mode_used}"]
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
            st.rerun()


if __name__ == "__main__":
    main()
