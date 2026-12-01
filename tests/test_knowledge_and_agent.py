"""Unit tests for KnowledgeBase, streaming GovDocAgent, and live web search integration."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from src.agent import GovDocAgent
from src.i18n import detect_language_from_text, resolve_target_language
from src.knowledge_base import KnowledgeBase
from src.llm_provider import LLMProviderError
from src.web_search import SearchResult


@dataclass
class FakeSuccessLLM:
    tokens: tuple[str, ...] = ("Mocked ", "grounded ", "response")

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> str:
        return "".join(self.stream_chat(messages, temperature=temperature))

    def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[str]:
        assert messages[0]["role"] == "system"
        assert "VERIFIED SERVICE CONTEXT" in messages[0]["content"] or "LIVE .GOV.IN WEB RESULTS" in messages[0]["content"]
        yield from self.tokens


class FakeFailingLLM:
    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> str:
        raise LLMProviderError("Ollama not running")

    def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[str]:
        raise LLMProviderError("Ollama not running")
        yield ""  # pragma: no cover


def fake_web_search(query: str, max_results: int = 5) -> list[SearchResult]:
    return [
        SearchResult(
            title="Ayushman Bharat PM-JAY Official Portal",
            url="https://pmjay.gov.in",
            snippet="Required documents include Aadhaar Card, Ration Card, and family ID.",
        )
    ][:max_results]


def test_find_service_driving_license_and_subtype() -> None:
    kb = KnowledgeBase()
    svc = kb.find_service("i want to apply for driving liceance")
    assert svc is not None
    assert svc["id"] == "driving_license"

    svc2 = kb.find_service("need documents for permanent driving license")
    assert svc2 is not None
    assert svc2["id"] == "driving_license"
    sub = kb.detect_subtype(svc2, "need documents for permanent driving license")
    assert sub["id"] == "permanent_dl"


def test_find_service_with_common_queries() -> None:
    kb = KnowledgeBase()
    assert kb.find_service("apply for indian passport")["id"] == "passport"
    assert kb.find_service("how to get pan card")["id"] == "pan_card"
    assert kb.find_service("new voter id card")["id"] == "voter_id"
    assert kb.find_service("aadhaar address update")["id"] == "aadhaar"
    assert kb.find_service("need income certificate")["id"] == "state_certificates"


def test_age_filter_marks_form_1a_for_under_40() -> None:
    kb = KnowledgeBase()
    svc = kb.get_service("driving_license")
    assert svc is not None
    _, docs_young = kb.get_documents_for_context(svc, subtype_id="learners_licence", age=24)
    form_1a_young = next(d for d in docs_young if d["id"] == "form_1a")
    assert form_1a_young["applicable_for_user"] is False

    _, docs_40plus = kb.get_documents_for_context(svc, subtype_id="learners_licence", age=45)
    form_1a_40plus = next(d for d in docs_40plus if d["id"] == "form_1a")
    assert form_1a_40plus["applicable_for_user"] is True


def test_agent_offline_and_followup_alternatives() -> None:
    kb = KnowledgeBase()
    agent = GovDocAgent(kb=kb, llm_client=None, provider_name="offline", enable_web_search=False)

    resp1 = agent.respond("What documents do I need for a Driving Licence?")
    assert resp1.service_id == "driving_license"
    assert resp1.subtype_id == "learners_licence"
    assert "Proof of Age" in resp1.reply
    assert resp1.mode_used == "offline"

    resp2 = agent.respond(
        "I don't have electricity bill, what alternatives work?",
        active_service_id=resp1.service_id,
        active_subtype_id=resp1.subtype_id,
    )
    assert resp2.service_id == "driving_license"
    assert "Accepted Document Alternatives" in resp2.reply
    assert "Aadhaar Card" in resp2.reply


def test_agent_streaming_and_graceful_fallback() -> None:
    kb = KnowledgeBase()

    ok_agent = GovDocAgent(
        kb=kb,
        llm_client=FakeSuccessLLM(),
        provider_name="ollama",
        enable_web_search=False,
    )
    handle = ok_agent.prepare_stream("Documents for passport")
    chunks = list(handle.stream())
    assert chunks == ["Mocked ", "grounded ", "response"]
    assert handle.service_id == "passport"
    assert handle.mode_used == "ollama"

    fallback_agent = GovDocAgent(
        kb=kb,
        llm_client=FakeFailingLLM(),
        provider_name="ollama",
        enable_web_search=False,
    )
    fb_resp = fallback_agent.respond("Documents for passport")
    assert fb_resp.service_id == "passport"
    assert fb_resp.mode_used == "offline (fallback)"
    assert fb_resp.warning is not None
    assert "Indian Passport" in fb_resp.reply


def test_agent_open_web_search_for_unlisted_service() -> None:
    kb = KnowledgeBase()
    agent = GovDocAgent(
        kb=kb,
        llm_client=FakeSuccessLLM(tokens=("Ayushman ", "guide")),
        provider_name="ollama",
        enable_web_search=True,
        search_fn=fake_web_search,
    )
    resp = agent.respond("What documents are needed for Ayushman Bharat card?")
    assert resp.service_id is None
    assert len(resp.web_results) == 1
    assert resp.web_results[0].url == "https://pmjay.gov.in"
    assert resp.reply == "Ayushman guide"


def test_multilingual_detection_and_service_matching() -> None:
    assert detect_language_from_text("ஓட்டுநர் உரிமம் விண்ணப்பிக்க என்ன ஆவணங்கள் வேண்டும்?") == "ta"
    assert detect_language_from_text("पासपोर्ट बनवाने के लिए क्या दस्तावेज़ चाहिए?") == "hi"
    assert detect_language_from_text("Documents for driving licence") == "en"

    kb = KnowledgeBase()
    ta_svc = kb.find_service("ஓட்டுநர் உரிமம் விண்ணப்பிக்க என்ன ஆவணங்கள் வேண்டும்?")
    assert ta_svc is not None
    assert ta_svc["id"] == "driving_license"

    hi_svc = kb.find_service("पासपोर्ट बनवाने के लिए क्या दस्तावेज़ चाहिए?")
    assert hi_svc is not None
    assert hi_svc["id"] == "passport"

    ta_lang = resolve_target_language("auto", "ஓட்டுநர் உரிமம் விண்ணப்பிக்க என்ன ஆவணங்கள் வேண்டும்?")
    assert ta_lang.code == "ta"

    captured_messages: list[dict[str, str]] = []

    class CapturingLLM:
        def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[str]:
            captured_messages.extend(messages)
            yield "தமிழ் பதில்"

    agent = GovDocAgent(kb=kb, llm_client=CapturingLLM(), provider_name="ollama", enable_web_search=False)
    resp = agent.respond("What documents are needed for Driving Licence?", language="ta")
    assert resp.service_id == "driving_license"
    assert "Tamil (தமிழ்)" in captured_messages[0]["content"]
    assert resp.reply == "தமிழ் பதில்"
