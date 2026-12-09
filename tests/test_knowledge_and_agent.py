"""Unit tests for KnowledgeBase, streaming GovDocAgent, and live web search integration."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from src.agent import GovDocAgent
from src.i18n import SUPPORTED_LANGUAGES, detect_language_from_text, get_ui_strings, resolve_target_language
from src.knowledge_base import KnowledgeBase
from src.llm_provider import GeminiProvider, GroqProvider, LLMProviderError, OllamaProvider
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
    for query, expected_id in (
        ("apply for indian passport", "passport"),
        ("how to get pan card", "pan_card"),
        ("new voter id card", "voter_id"),
        ("aadhaar address update", "aadhaar"),
        ("need income certificate", "state_certificates"),
    ):
        svc = kb.find_service(query)
        assert svc is not None, query
        assert svc["id"] == expected_id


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
        def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> str:
            return "".join(self.stream_chat(messages, temperature=temperature))

        def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[str]:
            captured_messages.extend(messages)
            yield "தமிழ் பதில்"

    agent = GovDocAgent(kb=kb, llm_client=CapturingLLM(), provider_name="ollama", enable_web_search=False)
    resp = agent.respond("What documents are needed for Driving Licence?", language="ta")
    assert resp.service_id == "driving_license"
    assert "Tamil (தமிழ்)" in captured_messages[0]["content"]
    assert resp.reply == "தமிழ் பதில்"


def test_gemini_payload_normalizes_turns() -> None:
    provider = GeminiProvider(api_key="test-key")
    payload = provider._build_payload(
        messages=[
            {"role": "system", "content": "sys"},
            {"role": "assistant", "content": "orphan model msg"},
            {"role": "user", "content": "u1"},
            {"role": "user", "content": "u2"},
            {"role": "assistant", "content": "a1"},
        ],
        temperature=0.2,
    )
    contents = payload["contents"]
    assert isinstance(contents, list)
    assert [c["role"] for c in contents] == ["user", "model"]
    assert len(contents[0]["parts"]) == 2


def test_provider_handles_malformed_and_http_errors(monkeypatch) -> None:
    class FakeResp:
        def __init__(self, status_code: int, text: str = "", json_data=None, lines=None) -> None:
            self.status_code = status_code
            self.ok = 200 <= status_code < 400
            self.text = text
            self.reason = "Error"
            self._json_data = json_data
            self._lines = lines or []

        def raise_for_status(self) -> None:
            if not self.ok:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self):
            if self._json_data is None:
                raise ValueError("Invalid JSON")
            return self._json_data

        def iter_lines(self, decode_unicode: bool = True):
            return iter(self._lines)

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

    monkeypatch.setattr("src.llm_provider.requests.get", lambda *a, **kw: FakeResp(200, text="not json"))
    ok, models, _ = OllamaProvider.check_status("http://localhost:11434")
    assert ok is False
    assert models == []

    monkeypatch.setattr(
        "src.llm_provider.requests.post",
        lambda *a, **kw: FakeResp(400, json_data={"error": {"message": "Invalid API key"}}),
    )
    for provider in (GeminiProvider(api_key="bad"), GroqProvider(api_key="bad")):
        try:
            list(provider.stream_chat([{"role": "user", "content": "hi"}]))
            raise AssertionError("Expected LLMProviderError")
        except LLMProviderError as exc:
            assert "Invalid API key" in str(exc)

    monkeypatch.setattr(
        "src.llm_provider.requests.post",
        lambda *a, **kw: FakeResp(200, lines=["not-valid-json"]),
    )
    try:
        list(OllamaProvider().stream_chat([{"role": "user", "content": "hi"}]))
        raise AssertionError("Expected LLMProviderError")
    except LLMProviderError:
        pass


def test_ui_strings_typed_starters() -> None:
    assert SUPPORTED_LANGUAGES[0].code == "ta"
    assert all(lang.code != "auto" for lang in SUPPORTED_LANGUAGES)
    kb = KnowledgeBase()
    service_ids = {s["id"] for s in kb.list_services()}
    for lang in SUPPORTED_LANGUAGES:
        if lang.code == "auto":
            continue
        ui = get_ui_strings(lang.code)
        assert isinstance(ui["starters"], list)
        assert len(ui["starters"]) > 0
        assert set(ui["service_labels"].keys()) == service_ids
        assert ui["all_services_btn"]
        assert ui["followup_missing"]
        assert ui["followup_fees"]
        assert ui["followup_steps"]
        if lang.code != "en":
            assert ui["app_title"] != get_ui_strings("en")["app_title"]
            assert ui["chat_header"] != get_ui_strings("en")["chat_header"]
            assert ui["checklist_header"] != get_ui_strings("en")["checklist_header"]
    # Auto mode adapts UI strings when fallback_text is in a non-English script
    auto_te = get_ui_strings("auto", fallback_text="డ్రైవింగ్ లైసెన్స్ కోసం ఏ పత్రాలు కావాలి?")
    assert auto_te["chat_header"] == get_ui_strings("te")["chat_header"]



def test_agent_switches_from_active_service_to_unlisted_scheme() -> None:
    kb = KnowledgeBase()
    agent = GovDocAgent(
        kb=kb,
        llm_client=FakeSuccessLLM(tokens=("Ayushman ", "guide")),
        provider_name="ollama",
        enable_web_search=True,
        search_fn=fake_web_search,
    )
    resp = agent.respond(
        "What documents are needed for Ayushman Bharat card?",
        active_service_id="driving_license",
        active_subtype_id="learners_licence",
    )
    assert resp.service_id is None
    assert len(resp.web_results) == 1
    assert resp.reply == "Ayushman guide"


def test_new_services_and_tamil_offline_localization() -> None:
    kb = KnowledgeBase()
    assert len(kb.list_services()) == 11
    for query, expected_id in (
        ("how to register birth certificate", "birth_marriage_cert"),
        ("epfo uan kyc pf withdrawal", "epfo_uan"),
        ("pm kisan registration documents", "pm_kisan"),
        ("nsp scholarship otr documents", "scholarship_nsp"),
    ):
        svc = kb.find_service(query)
        assert svc is not None, query
        assert svc["id"] == expected_id

    agent = GovDocAgent(kb=kb, llm_client=None, provider_name="offline", enable_web_search=False)
    ta_resp = agent.respond("What documents do I need for a Driving Licence?", language="ta")
    assert "கட்டாயம்" in ta_resp.reply
    assert "அதிகாரப்பூர்வ இணையதளம்" in ta_resp.reply
