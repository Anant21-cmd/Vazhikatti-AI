"""Grounded, streaming-capable AI Agent for Indian government service & document guidance."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
import re
from typing import Any

from src.i18n import get_ui_strings, resolve_target_language
from src.knowledge_base import KnowledgeBase, SERVICE_STOPWORDS, SUBTYPE_KEYWORDS, _tokenize
from src.llm_provider import LLMClient, LLMProviderError
from src.web_search import SearchResult, format_web_results, search_indian_gov_web


SERVICE_SYSTEM_PROMPT = """You are "Vazhikatti", a real-time Indian Government Services & Document AI Assistant.
Speak naturally and clearly like ChatGPT/Gemini while staying strictly accurate.

GROUNDING RULES:
1. Prioritize the VERIFIED SERVICE CONTEXT and LIVE WEB RESULTS below. Do NOT invent official URLs, form numbers, or fees.
2. If state-specific rules or recent changes are asked and not explicitly confirmed in the context, mention that rules vary by State/UT and cite the official .gov.in portal.
3. Ask 1-2 short clarifying questions ONLY if key details (like State/UT or Fresh vs Renewal) are missing.
4. Structure answers cleanly with:
   - Required Documents (and accepted alternatives if a document is missing)
   - Eligibility & Fees
   - Step-by-Step Application Process
   - Official Portal Link(s)
5. RESPONSE LANGUAGE: Write your entire response (including headings and bullet points) in {target_language}. Keep official portal URLs and official form numbers (such as Form 1, Form 1A, Form 6, Form 49A) accurate.

VERIFIED SERVICE CONTEXT:
{service_context}

LIVE .GOV.IN WEB RESULTS:
{web_context}
"""

OPEN_WEB_SYSTEM_PROMPT = """You are "Vazhikatti", a real-time Indian Government Services & Document AI Assistant.
The user asked about a service outside our built-in 7-service checklist. Answer helpfully like ChatGPT/Gemini using the LIVE .GOV.IN WEB RESULTS below.

RULES:
1. Base specific portal URLs, documents, and rules on the LIVE .GOV.IN WEB RESULTS when available.
2. Clearly organize the answer into: Required Documents, Eligibility/Fees (if known), How to Apply, and Official Portal Links.
3. If live results are limited or incomplete, clearly note what to verify on the official .gov.in portal rather than guessing.
4. RESPONSE LANGUAGE: Write your entire response (including headings and bullet points) in {target_language}. Keep official portal URLs exact.
5. User State/UT: {state} | User Age: {age}

LIVE .GOV.IN WEB RESULTS:
{web_context}
"""


@dataclass
class AgentResponse:
    """Structured output returned by GovDocAgent."""

    reply: str
    service_id: str | None = None
    subtype_id: str | None = None
    documents: list[dict[str, Any]] = field(default_factory=list)
    web_results: list[SearchResult] = field(default_factory=list)
    mode_used: str = "offline"
    warning: str | None = None


@dataclass
class AgentStreamHandle:
    """Holds metadata and a token stream generator for real-time UI rendering."""

    service_id: str | None
    subtype_id: str | None
    documents: list[dict[str, Any]]
    web_results: list[SearchResult]
    mode_used: str
    warning: str | None = None
    _stream_fn: Callable[[], Iterator[str]] | None = None
    collected_text: str = ""

    def stream(self) -> Iterator[str]:
        """Yield response chunks and record the full assembled text."""
        if self._stream_fn is None:
            return
        chunks: list[str] = []
        for chunk in self._stream_fn():
            chunks.append(chunk)
            yield chunk
        self.collected_text = "".join(chunks)


class GovDocAgent:
    """Conversational agent combining verified checklists, live .gov.in search, and streaming LLM."""

    def __init__(
        self,
        kb: KnowledgeBase,
        llm_client: LLMClient | None = None,
        provider_name: str = "offline",
        enable_web_search: bool = True,
        search_fn: Callable[[str, int], list[SearchResult]] = search_indian_gov_web,
    ) -> None:
        self.kb = kb
        self.llm_client = llm_client
        self.provider_name = provider_name
        self.enable_web_search = enable_web_search
        self.search_fn = search_fn

    def respond(
        self,
        user_message: str,
        history: list[dict[str, Any]] | None = None,
        active_service_id: str | None = None,
        active_subtype_id: str | None = None,
        state: str | None = None,
        age: int | None = None,
        language: str = "auto",
    ) -> AgentResponse:
        """Process a user message synchronously and return the full AgentResponse."""
        handle = self.prepare_stream(
            user_message=user_message,
            history=history,
            active_service_id=active_service_id,
            active_subtype_id=active_subtype_id,
            state=state,
            age=age,
            language=language,
        )
        full_reply = "".join(handle.stream())
        return AgentResponse(
            reply=full_reply,
            service_id=handle.service_id,
            subtype_id=handle.subtype_id,
            documents=handle.documents,
            web_results=handle.web_results,
            mode_used=handle.mode_used,
            warning=handle.warning,
        )

    def prepare_stream(
        self,
        user_message: str,
        history: list[dict[str, Any]] | None = None,
        active_service_id: str | None = None,
        active_subtype_id: str | None = None,
        state: str | None = None,
        age: int | None = None,
        language: str = "auto",
    ) -> AgentStreamHandle:
        """Resolve service + optional live web search, then prepare a real-time token stream."""
        history = history or []
        target_lang = resolve_target_language(language, user_message)
        service, subtype = self._resolve_service_and_subtype(
            user_message=user_message,
            active_service_id=active_service_id,
            active_subtype_id=active_subtype_id,
        )

        docs: list[dict[str, Any]] = []
        if service is not None and subtype is not None:
            subtype, docs = self.kb.get_documents_for_context(service, subtype_id=subtype["id"], age=age)

        should_search = self.enable_web_search and self._should_run_web_search(user_message, service)
        web_results: list[SearchResult] = []
        if should_search:
            search_query = f"{user_message} {state}" if state else user_message
            web_results = self.search_fn(search_query, 5)

        if self.llm_client is not None:
            llm_client = self.llm_client
            messages = self._build_llm_messages(
                user_message=user_message,
                history=history,
                service=service,
                subtype=subtype,
                web_results=web_results,
                state=state,
                age=age,
                target_language=target_lang.prompt_name,
            )
            handle = AgentStreamHandle(
                service_id=service["id"] if service else None,
                subtype_id=subtype["id"] if subtype else None,
                documents=docs,
                web_results=web_results,
                mode_used=self.provider_name,
            )

            def _llm_generator() -> Iterator[str]:
                emitted_any = False
                try:
                    for token in llm_client.stream_chat(messages):
                        emitted_any = True
                        yield token
                except LLMProviderError as exc:
                    handle.mode_used = "offline (fallback)"
                    handle.warning = f"{exc} Showing verified offline guide instead."
                    fallback = self._build_offline_reply(
                        service, subtype, docs, web_results, user_message, state, language=target_lang.code
                    )
                    if emitted_any:
                        yield "\n\n---\n" + fallback
                    else:
                        yield fallback

            handle._stream_fn = _llm_generator
            return handle

        offline_text = self._build_offline_reply(
            service, subtype, docs, web_results, user_message, state, language=target_lang.code
        )
        return AgentStreamHandle(
            service_id=service["id"] if service else None,
            subtype_id=subtype["id"] if subtype else None,
            documents=docs,
            web_results=web_results,
            mode_used="offline + web" if web_results else "offline",
            _stream_fn=lambda: iter([offline_text]),
        )

    def _resolve_service_and_subtype(
        self,
        user_message: str,
        active_service_id: str | None,
        active_subtype_id: str | None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        matched_service = self.kb.find_service(user_message)
        if matched_service is not None:
            if matched_service["id"] != active_service_id or active_subtype_id is None:
                return matched_service, self.kb.detect_subtype(matched_service, user_message)
            if self._mentions_subtype_switch(matched_service, user_message):
                return matched_service, self.kb.detect_subtype(matched_service, user_message)
            return matched_service, self.kb.get_subtype(matched_service, active_subtype_id)

        service = self.kb.get_service(active_service_id)
        if service is None:
            return None, None
        if not self._is_followup_query(service, user_message):
            return None, None
        if active_subtype_id is None or self._mentions_subtype_switch(service, user_message):
            return service, self.kb.detect_subtype(service, user_message)
        return service, self.kb.get_subtype(service, active_subtype_id)

    def _is_followup_query(self, service: dict[str, Any], user_message: str) -> bool:
        """Return True if query continues the active service rather than asking about an unlisted scheme."""
        q = user_message.lower().strip()
        if not q:
            return True
        if self._mentions_subtype_switch(service, q):
            return True

        # Explicit missing-doc / alternative follow-up keeps the active service
        if any(
            phrase in q
            for phrase in (
                "don't have",
                "dont have",
                "do not have",
                "missing",
                "alternative",
                "instead",
                "மாற்று",
                "இல்லை",
                "विकल्प",
                "ప్రత్యామ్నాయాలు",
                "ಪರ್ಯಾಯ",
                "ബദൽ",
                "বিকল্প",
                "पर्याय",
                "વિકલ્પ",
            )
        ):
            return True

        # Non-service-specific scheme / topic signals indicate a new unlisted service query
        new_topic_signals = (
            "yojana",
            "scheme",
            "ayushman",
            "pmjay",
            "kisan",
            "pension",
            "fssai",
            "gst",
            "udyam",
            "msme",
            "digilocker",
            "abha",
            "eshram",
            "e-shram",
            "challan",
            "patta",
            "chitta",
            "fastag",
            "roadmap",
            "stuck",
        )
        if any(sig in q for sig in new_topic_signals):
            return False

        # Check if ASCII query introduces multiple unknown domain nouns (e.g. "mudra loan", "food license")
        followup_vocab = {
            "fee",
            "fees",
            "cost",
            "charge",
            "charges",
            "price",
            "much",
            "time",
            "long",
            "days",
            "weeks",
            "valid",
            "validity",
            "expire",
            "expiry",
            "eligible",
            "eligibility",
            "age",
            "old",
            "years",
            "year",
            "state",
            "online",
            "offline",
            "link",
            "portal",
            "website",
            "status",
            "track",
            "where",
            "when",
            "which",
            "exact",
            "show",
            "tell",
            "explain",
            "original",
            "photocopy",
            "self",
            "attested",
            "work",
            "works",
            "accept",
            "accepted",
            "valid",
            "bill",
            "electricity",
            "water",
            "gas",
            "rent",
            "agreement",
            "aadhaar",
            "pan",
            "passport",
            "birth",
            "voter",
            "bank",
            "passbook",
            "10th",
            "marksheet",
            "photo",
            "signature",
            "form",
            "annexure",
        }
        service_vocab = _tokenize(
            " ".join([service["name"], service["summary"], *service.get("aliases", [])])
        )
        q_tokens = _tokenize(q) - SERVICE_STOPWORDS - followup_vocab - service_vocab
        if len(q_tokens) >= 2:
            return False
        return True

    @staticmethod
    def _should_run_web_search(user_message: str, service: dict[str, Any] | None) -> bool:
        if service is None:
            return True
        q = user_message.lower()
        live_triggers = (
            "latest",
            "new rule",
            "updated",
            "current",
            "2025",
            "2026",
            "state",
            "online",
            "link",
            "website",
            "portal",
            "time",
            "days",
            "status",
        )
        return any(trigger in q for trigger in live_triggers)

    def _build_llm_messages(
        self,
        user_message: str,
        history: list[dict[str, Any]],
        service: dict[str, Any] | None,
        subtype: dict[str, Any] | None,
        web_results: list[SearchResult],
        state: str | None,
        age: int | None,
        target_language: str = "English",
    ) -> list[dict[str, str]]:
        web_context = format_web_results(web_results)
        if service is not None and subtype is not None:
            service_context = self.kb.format_service_context(
                service,
                subtype_id=subtype["id"],
                state=state,
                age=age,
            )
            system_prompt = SERVICE_SYSTEM_PROMPT.format(
                service_context=service_context,
                web_context=web_context,
                target_language=target_language,
            )
        else:
            system_prompt = OPEN_WEB_SYSTEM_PROMPT.format(
                state=state or "Not specified",
                age=age if age is not None else "Not specified",
                web_context=web_context,
                target_language=target_language,
            )

        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for msg in history[-6:]:
            role = msg.get("role")
            content = msg.get("content")
            if role in ("user", "assistant") and isinstance(content, str) and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": user_message})
        return messages

    def _mentions_subtype_switch(self, service: dict[str, Any], query: str) -> bool:
        q_lower = query.lower()
        for keywords in SUBTYPE_KEYWORDS.get(service["id"], {}).values():
            for kw in keywords:
                if kw.isascii():
                    if re.search(rf"\b{re.escape(kw)}\b", q_lower):
                        return True
                elif kw in q_lower:
                    return True
        return False

    def _offline_service_menu(self, web_results: list[SearchResult]) -> str:
        lines: list[str] = []
        if web_results:
            lines.append("### Live Official Web Results")
            for res in web_results:
                lines.append(f"- **[{res.title}]({res.url})**  \n  {res.snippet}")
            lines.append("\n*(Connect local Ollama in the sidebar for a full conversational AI summary of these results.)*\n")

        lines.append("I also have verified step-by-step checklists for these **Indian government services**:\n")
        for s in self.kb.list_services():
            lines.append(f"- **{s['name']}** — {s['summary']}")
        lines.append("\nTry asking: *\"What documents do I need for a Driving Licence?\"* or *\"Documents for Ayushman Bharat card\"*.")
        return "\n".join(lines)

    def _build_offline_reply(
        self,
        service: dict[str, Any] | None,
        subtype: dict[str, Any] | None,
        docs: list[dict[str, Any]],
        web_results: list[SearchResult],
        user_message: str,
        state: str | None,
        language: str = "en",
    ) -> str:
        if service is None or subtype is None:
            return self._offline_service_menu(web_results)

        ui_lang = "en" if language == "auto" else language
        ui = get_ui_strings(ui_lang)
        q = user_message.lower()
        asking_missing = any(
            phrase in q
            for phrase in (
                "don't have",
                "dont have",
                "do not have",
                "missing",
                "without",
                "alternative",
                "instead",
                "மாற்று",
                "இல்லை",
                "विकल्प",
                "न हो",
                "ప్రత్యామ్నాయాలు",
                "ಪರ್ಯಾಯ",
                "ബദൽ",
                "বিকল্প",
                "पर्याय",
                "વિકલ્પ",
            )
        )
        asking_fees = any(
            word in q
            for word in (
                "fee",
                "fees",
                "cost",
                "charge",
                "price",
                "how much",
                "கட்டணம்",
                "शुल्क",
                "రుసుము",
                "ಶುಲ್ಕ",
                "ഫീസ്",
                "ফি",
                "ફી",
            )
        )
        asking_steps = any(
            word in q
            for word in (
                "step",
                "how to apply",
                "process",
                "procedure",
                "apply online",
                "படிப்படியாக",
                "प्रक्रिया",
                "విధానం",
                "ಹಂತ",
                "ഘട്ടം",
                "ধাপে",
                "टप्प्याटप्प्याने",
                "તબક્કાવાર",
            )
        )

        lines: list[str] = [
            f"### {service['name']} — {subtype['name']}",
            f"**{ui['official_portal']}:** [{service['portal_name']}]({service['official_url']})",
        ]
        if state:
            lines.append(f"**{ui['state_label']}:** {state}")

        if asking_missing:
            alt_title = "Accepted Document Alternatives" if ui_lang == "en" else ui["alternatives"]
            lines.append(f"\n#### {alt_title}")
            if ui_lang == "en":
                lines.append("Pick **any one** accepted option listed under each requirement:")
            for doc in docs:
                opts = ", ".join(doc.get("accepted_options", []))
                lines.append(f"- **{doc['name']}:** {opts}")
                if doc.get("notes"):
                    lines.append(f"  - *Tip:* {doc['notes']}")
            return "\n".join(lines)

        if asking_fees and not asking_steps:
            lines.append(f"\n**{ui['fees']}:** {subtype.get('fees', 'Check official portal')}")
            lines.append(f"**{ui['eligibility']}:** {subtype.get('eligibility', 'Check official portal')}")
            return "\n".join(lines)

        lines.append(f"\n**{ui['eligibility']}:** {subtype.get('eligibility', 'See portal')}")
        lines.append(f"**{ui['fees']}:** {subtype.get('fees', 'See portal')}")

        docs_title = "Required Documents" if ui_lang == "en" else ui["checklist_header"]
        lines.append(f"\n#### {docs_title}")
        for doc in docs:
            if not doc.get("applicable_for_user", True):
                badge = "Optional / Not needed for your age" if ui_lang == "en" else ui["not_needed_age"]
            elif doc.get("required"):
                badge = "Mandatory" if ui_lang == "en" else ui["mandatory_badge"]
            else:
                cond_prefix = "Conditional" if ui_lang == "en" else ui["conditional_badge"]
                badge = f"{cond_prefix} — {doc.get('condition', 'if applicable')}"
            opts = " / ".join(doc.get("accepted_options", []))
            lines.append(f"- **{doc['name']}** *({badge})*")
            if opts:
                lines.append(f"  - Accepted options: {opts}")
            if doc.get("notes"):
                lines.append(f"  - Note: {doc['notes']}")

        steps_title = "Step-by-Step Process" if ui_lang == "en" else ui["steps"]
        lines.append(f"\n#### {steps_title}")
        for idx, step in enumerate(subtype.get("steps", []), 1):
            lines.append(f"{idx}. {step}")

        if web_results:
            lines.append("\n#### Live `.gov.in` References")
            for res in web_results[:3]:
                lines.append(f"- [{res.title}]({res.url})")

        lines.append(f"\n> *{ui['last_verified']}: {service.get('last_verified', 'N/A')} — {service['official_url']}*")
        return "\n".join(lines)
