"""Multilingual configuration, Indic script auto-detection, and UI text helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypedDict


class UIStrings(TypedDict):
    app_title: str
    app_subtitle: str
    chat_header: str
    checklist_header: str
    try_asking: str
    chat_placeholder: str
    starters: list[str]
    checklist_empty: str
    official_portal: str
    last_verified: str
    category_label: str
    eligibility: str
    fees: str
    alternatives: str
    steps: str


@dataclass(frozen=True)
class LanguageOption:
    code: str
    label: str
    prompt_name: str


SUPPORTED_LANGUAGES: tuple[LanguageOption, ...] = (
    LanguageOption("auto", "Auto-detect (Match user)", "the same language as the user's message"),
    LanguageOption("en", "English", "English"),
    LanguageOption("hi", "हिन्दी (Hindi)", "Hindi (हिन्दी)"),
    LanguageOption("ta", "தமிழ் (Tamil)", "Tamil (தமிழ்)"),
    LanguageOption("te", "తెలుగు (Telugu)", "Telugu (తెలుగు)"),
    LanguageOption("kn", "ಕನ್ನಡ (Kannada)", "Kannada (ಕನ್ನಡ)"),
    LanguageOption("ml", "മലയാളം (Malayalam)", "Malayalam (മലയാളം)"),
    LanguageOption("bn", "বাংলা (Bengali)", "Bengali (বাংলা)"),
    LanguageOption("mr", "मराठी (Marathi)", "Marathi (मराठी)"),
    LanguageOption("gu", "ગુજરાતી (Gujarati)", "Gujarati (ગુજરાતી)"),
)

LANGUAGE_BY_CODE: dict[str, LanguageOption] = {lang.code: lang for lang in SUPPORTED_LANGUAGES}

# Unicode block ranges for Indic script auto-detection.
SCRIPT_RANGES: tuple[tuple[int, int, str], ...] = (
    (0x0B80, 0x0BFF, "ta"),  # Tamil
    (0x0C00, 0x0C7F, "te"),  # Telugu
    (0x0C80, 0x0CFF, "kn"),  # Kannada
    (0x0D00, 0x0D7F, "ml"),  # Malayalam
    (0x0980, 0x09FF, "bn"),  # Bengali
    (0x0A80, 0x0AFF, "gu"),  # Gujarati
    (0x0900, 0x097F, "hi"),  # Devanagari (Hindi / Marathi)
)

UI_STRINGS: dict[str, UIStrings] = {
    "en": {
        "app_title": "Vazhikatti — Real-Time India Government Document Assistant",
        "app_subtitle": "Ask in English, Hindi, Tamil, or any Indian language about required documents, alternatives, fees, and steps.",
        "chat_header": "Ask Vazhikatti",
        "checklist_header": "Document Checklist",
        "try_asking": "Try asking:",
        "chat_placeholder": "Ask in English, हिन्दी, தமிழ், తెలుగు, etc...",
        "starters": [
            "I want to apply for a driving licence, what documents are needed?",
            "ड्राइविंग लाइसेंस बनवाने के लिए क्या दस्तावेज़ चाहिए?",
            "ஓட்டுநர் உரிமம் விண்ணப்பிக்க என்ன ஆவணங்கள் வேண்டும்?",
            "Documents needed for Ayushman Bharat health card?",
        ],
        "checklist_empty": "Ask any question in the chat or click a service in the sidebar to see its interactive document checklist.",
        "official_portal": "Official Portal",
        "last_verified": "Last verified",
        "category_label": "Application Category",
        "eligibility": "Eligibility",
        "fees": "Fees",
        "alternatives": "Accepted alternatives & notes",
        "steps": "Step-by-step application process",
    },
    "hi": {
        "app_title": "वज़िकाट्टी (Vazhikatti) — भारत सरकारी दस्तावेज़ और सेवा मार्गदर्शक",
        "app_subtitle": "ड्राइविंग लाइसेंस, पासपोर्ट, पैन, आधार या किसी भी सरकारी योजना के आवश्यक दस्तावेज़ पूछें।",
        "chat_header": "वज़िकाट्टी से पूछें",
        "checklist_header": "दस्तावेज़ चेकलिस्ट",
        "try_asking": "ये सवाल पूछकर देखें:",
        "chat_placeholder": "अपना सवाल हिन्दी या किसी भी भाषा में लिखें...",
        "starters": [
            "ड्राइविंग लाइसेंस बनवाने के लिए कौन-कौन से दस्तावेज़ चाहिए?",
            "नए पासपोर्ट के लिए क्या डॉक्यूमेंट लगते हैं?",
            "आयुष्मान भारत कार्ड के लिए क्या दस्तावेज़ चाहिए?",
            "आधार कार्ड में पता बदलने के लिए क्या लगेगा?",
        ],
        "checklist_empty": "चैट में कोई सवाल पूछें या बाईं ओर से सेवा चुनें।",
        "official_portal": "आधिकारिक पोर्टल",
        "last_verified": "अंतिम सत्यापन",
        "category_label": "आवेदन श्रेणी",
        "eligibility": "पात्रता",
        "fees": "शुल्क",
        "alternatives": "स्वीकृत विकल्प और नोट्स",
        "steps": "आवेदन की चरण-दर-चरण प्रक्रिया",
    },
    "ta": {
        "app_title": "வழிகாட்டி (Vazhikatti) — இந்திய அரசு ஆவண உதவி AI",
        "app_subtitle": "ஓட்டுநர் உரிமம், பாஸ்போர்ட், பான் கார்டு, ஆதார் அல்லது பிற அரசு சேவைகளுக்கு தேவையான ஆவணங்களைக் கேளுங்கள்.",
        "chat_header": "வழிகாட்டியிடம் கேளுங்கள்",
        "checklist_header": "ஆவண சரிபார்ப்புப் பட்டியல்",
        "try_asking": "இவற்றைக் கேட்டுப் பாருங்கள்:",
        "chat_placeholder": "தமிழ், English அல்லது பிற மொழிகளில் கேளுங்கள்...",
        "starters": [
            "ஓட்டுநர் உரிமம் விண்ணப்பிக்க என்ன ஆவணங்கள் வேண்டும்?",
            "புதிய இந்திய பாஸ்போர்ட் பெற என்ன ஆவணங்கள் தேவை?",
            "ஆயுஷ்மான் பாரத் அட்டைக்கு என்ன ஆவணங்கள் வேண்டும்?",
            "ஆதார் முகவரி மாற்ற என்ன ஆவணங்கள் தேவை?",
        ],
        "checklist_empty": "அரட்டையில் கேளுங்கள் அல்லது இடது பக்கத்தில் ஒரு சேவையைத் தேர்ந்தெடுக்கவும்.",
        "official_portal": "அதிகாரப்பூர்வ இணையதளம்",
        "last_verified": "சரிபார்க்கப்பட்டது",
        "category_label": "விண்ணப்ப வகை",
        "eligibility": "தகுதி",
        "fees": "கட்டணம்",
        "alternatives": "மாற்று ஆவணங்கள் & குறிப்புகள்",
        "steps": "விண்ணப்பிக்கும் படிநிலைகள்",
    },
}


def detect_language_from_text(text: str) -> str:
    """Detect Indic script language code from text, falling back to 'en'."""
    for ch in text:
        cp = ord(ch)
        for start, end, code in SCRIPT_RANGES:
            if start <= cp <= end:
                return code
    return "en"


def resolve_target_language(language_code: str, user_message: str) -> LanguageOption:
    """Return the effective LanguageOption based on UI selection and message script."""
    if language_code == "auto":
        detected = detect_language_from_text(user_message)
        if detected != "en":
            return LANGUAGE_BY_CODE[detected]
        return LANGUAGE_BY_CODE["auto"]
    return LANGUAGE_BY_CODE.get(language_code, LANGUAGE_BY_CODE["auto"])


def get_ui_strings(language_code: str) -> UIStrings:
    """Return UI strings for the chosen language, defaulting to English."""
    return UI_STRINGS.get(language_code, UI_STRINGS["en"])
