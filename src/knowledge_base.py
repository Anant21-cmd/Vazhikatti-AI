"""Grounded knowledge base loader and search helpers for Indian government services."""

from __future__ import annotations

from difflib import SequenceMatcher
import json
import re
from pathlib import Path
from typing import Any


DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "services.json"

SUBTYPE_KEYWORDS: dict[str, dict[str, tuple[str, ...]]] = {
    "driving_license": {
        "learners_licence": ("learner", "learners", "learner's", "ll", "learning", "लर्निंग", "பழகுநர்"),
        "permanent_dl": ("permanent", "full dl", "main dl", "after ll", "स्थायी", "நிரந்தர"),
        "dl_renewal": ("renew", "renewal", "expired", "expire", "नवीनीकरण", "புதுப்பித்தல்"),
    },
    "passport": {
        "fresh_minor": ("minor", "child", "kid", "baby", "under 18", "बच्चे", "नाबालिग", "குழந்தை", "மைனர்"),
        "reissue": ("renew", "renewal", "reissue", "re-issue", "expired", "lost", "damaged", "नवीनीकरण", "புதுப்பித்தல்"),
        "fresh_adult": ("fresh", "new", "first time", "adult", "नया", "புதிய"),
    },
    "pan_card": {
        "pan_correction": ("correct", "correction", "update", "change", "reprint", "lost", "सुधार", "திருத்தம்"),
        "new_pan": ("new", "fresh", "first", "instant", "e-pan", "49a", "नया", "புதிய"),
    },
    "voter_id": {
        "voter_correction": ("correct", "correction", "shift", "transfer", "update", "form 8", "replace", "सुधार", "திருத்தம்"),
        "new_voter": ("new", "fresh", "register", "registration", "form 6", "first time", "नया", "புதிய"),
    },
    "aadhaar": {
        "address_update": (
            "address",
            "shift",
            "moved",
            "rent",
            "hof",
            "पता",
            "முகவரி",
            "చిరునామా",
            "ವಿಳಾಸ",
            "വിലാസം",
            "ঠিকানা",
            "पत्ता",
            "સરનામું",
        ),
        "new_or_demographic": ("new", "enroll", "enrol", "name", "dob", "mobile", "phone", "biometric", "नाम", "मोबाइल", "பெயர்"),
    },
    "state_certificates": {
        "income_certificate": ("income", "salary", "scholarship", "ews", "आय", "வருமான", "வருமானம்", "ఆదాయ"),
        "domicile_certificate": ("domicile", "residence", "resident", "native", "निवास", "मूल निवासी", "இருப்பிட", "வசிப்பிட"),
        "caste_certificate": ("caste", "obc", "sc", "st", "category", "ncl", "जाति", "சாதி", "குல", "కుల"),
    },
    "birth_marriage_cert": {
        "marriage_certificate": ("marriage", "wedding", "spouse", "திருமண", "शादी", "विवाह", "వివాహ", "ಮದುವೆ", "വിവാഹ", "বিবাহ", "लग्न", "લગ્ન"),
        "birth_certificate": ("birth", "newborn", "baby", "பிறப்பு", "जन्म", "జనన", "ಜನನ", "ജനന", "জন্ম", "जन्म", "જન્મ"),
    },
}

MULTILINGUAL_ALIASES: dict[str, tuple[str, ...]] = {
    "driving_license": (
        "ड्राइविंग लाइसेंस",
        "लर्निंग लाइसेंस",
        "गाड़ी का लाइसेंस",
        "ஓட்டுநர் உரிமம்",
        "டிரைவிங் லைசென்ஸ்",
        "డ్రైవింగ్ లైసెన్స్",
        "ಡ್ರೈವಿಂಗ್ ಲೈಸೆನ್ಸ್",
        "ഡ്രൈവിംഗ് ലൈസൻസ്",
        "ड्रायव्हिंग लायसन्स",
        "ড্রাইভিং লাইসেন্স",
        "ડ્રાઇવિંગ લાઇસન્સ",
    ),
    "passport": (
        "पासपोर्ट",
        "பாஸ்போர்ட்",
        "கடவுச்சீட்டு",
        "పాస్‌పోర్ట్",
        "పాస్పోర్ట్",
        "ಪಾಸ್‌ಪೋರ್ಟ್",
        "പാസ്‌പോർട്ട്",
        "পাসপোর্ট",
        "પાસપોર્ટ",
    ),
    "pan_card": (
        "पैन कार्ड",
        "पैन",
        "पॅन कार्ड",
        "पॅन",
        "பான் கார்டு",
        "பான் அட்டை",
        "పాన్ కార్డ్",
        "ಪ್ಯಾನ್ ಕಾರ್ಡ್",
        "പാൻ കാർഡ്",
        "প্যান কার্ড",
        "પાન કાર્ડ",
    ),
    "voter_id": (
        "वोटर आईडी",
        "मतदाता पहचान पत्र",
        "मतदार ओळखपत्र",
        "वोटर कार्ड",
        "வாக்காளர் அடையாள அட்டை",
        "வோட்டர் ஐடி",
        "ఓటరు గుర్తింపు కార్డు",
        "ఓటర్ ఐడి",
        "ಮತದಾರರ ಗುರುತಿನ ಚೀಟಿ",
        "വോട്ടർ ഐഡി",
        "ভোটার আইডি",
        "મતદાર ઓળખપત્ર",
    ),
    "aadhaar": (
        "आधार",
        "आधार कार्ड",
        "ஆதார்",
        "ஆதார் கார்டு",
        "ఆధార్",
        "ఆధార్ కార్డ్",
        "ಆಧಾರ್",
        "ആധാർ",
        "আধার",
        "આધાર",
    ),
    "state_certificates": (
        "आय प्रमाण पत्र",
        "जाति प्रमाण पत्र",
        "निवास प्रमाण पत्र",
        "मूल निवास",
        "வருமான சான்றிதழ்",
        "சாதி சான்றிதழ்",
        "இருப்பிட சான்றிதழ்",
        "ஆதாய சான்றிதழ்",
        "ఆదాయ ధృవీకరణ పత్రం",
        "కుల ధృవీకరణ పత్రం",
        "ಆದಾಯ ಪ್ರಮಾಣ ಪತ್ರ",
        "ಜಾತಿ ಪ್ರಮಾಣ ಪತ್ರ",
        "വരുമാന സർട്ടിഫിക്കറ്റ്",
        "उत्पन्नाचा दाखला",
        "जातीचा दाखला",
    ),
    "ration_card": (
        "राशन कार्ड",
        "ரேஷன் கார்டு",
        "குடும்ப அட்டை",
        "రేషన్ కార్డ్",
        "ಪಡಿತರ ಚೀಟಿ",
        "റേഷൻ കാർഡ്",
        "রেশন কার্ড",
        "રેશન કાર્ડ",
    ),
    "birth_marriage_cert": (
        "பிறப்பு சான்றிதழ்",
        "திருமண சான்றிதழ்",
        "जन्म प्रमाण पत्र",
        "विवाह प्रमाण पत्र",
        "జనన ధృవీకరణ పత్రం",
        "వివాహ ధృవీకరణ పత్రం",
        "ಜನನ ಪ್ರಮಾಣಪತ್ರ",
        "വിവാഹ സർട്ടിഫിക്കറ്റ്",
        "জন্ম শংসাপত্র",
        "जन्म दाखला",
        "જન્મ પ્રમાણપત્ર",
    ),
    "epfo_uan": (
        "பிஎஃப்",
        "ஈபிஎஃப்ஓ",
        "पीएफ",
        "ईपीएफओ",
        "పీఎఫ్",
        "ಪಿಎಫ್",
        "പിഎഫ്",
        "পিএফ",
    ),
    "pm_kisan": (
        "பிஎம் கிசான்",
        "पीएम किसान",
        "किसान सम्मान",
        "పీఎం కిసాన్",
        "ಪಿಎಂ ಕಿಸಾನ್",
        "പിഎം കിസാൻ",
        "পিএম কিষান",
    ),
    "scholarship_nsp": (
        "உதவித்தொகை",
        "छात्रवृत्ति",
        "స్కాలర్‌షిప్",
        "ವಿದ್ಯಾರ್ಥಿವೇತನ",
        "സ്കോളർഷിപ്പ്",
        "বৃত্তি",
        "शिष्यवृत्ती",
        "શિષ્યવૃત્તિ",
    ),
}


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


SERVICE_STOPWORDS = {
    "a",
    "an",
    "and",
    "apply",
    "applying",
    "are",
    "card",
    "certificate",
    "do",
    "doc",
    "docs",
    "document",
    "documents",
    "for",
    "from",
    "get",
    "how",
    "i",
    "in",
    "india",
    "indian",
    "is",
    "me",
    "my",
    "need",
    "needed",
    "new",
    "of",
    "on",
    "online",
    "or",
    "please",
    "process",
    "require",
    "required",
    "step",
    "steps",
    "the",
    "to",
    "update",
    "want",
    "what",
    "which",
    "with",
    "your",
}


class KnowledgeBase:
    """Loads verified service definitions and retrieves checklists by query and context."""

    def __init__(self, data_path: Path | str = DEFAULT_DATA_PATH) -> None:
        self.data_path = Path(data_path)
        with self.data_path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        self.metadata: dict[str, Any] = raw.get("metadata", {})
        self.services: list[dict[str, Any]] = raw.get("services", [])
        self._by_id: dict[str, dict[str, Any]] = {s["id"]: s for s in self.services}

    def list_services(self) -> list[dict[str, str]]:
        """Return lightweight summaries for all supported services."""
        return [
            {
                "id": s["id"],
                "name": s["name"],
                "portal_name": s["portal_name"],
                "official_url": s["official_url"],
                "summary": s["summary"],
            }
            for s in self.services
        ]

    def get_service(self, service_id: str | None) -> dict[str, Any] | None:
        """Fetch a service record by its ID."""
        if not service_id:
            return None
        return self._by_id.get(service_id)

    def find_service(self, query: str) -> dict[str, Any] | None:
        """Find the best matching service for a user query using alias & token scoring."""
        q_lower = query.lower().strip()
        if not q_lower:
            return None

        best_service: dict[str, Any] | None = None
        best_score = 0.0

        q_tokens = _tokenize(q_lower) - SERVICE_STOPWORDS

        for service in self.services:
            score = 0.0
            candidates = [
                service["name"],
                service["id"].replace("_", " "),
                *service.get("aliases", []),
                *MULTILINGUAL_ALIASES.get(service["id"], ()),
            ]
            for alias in candidates:
                alias_l = alias.lower()
                if alias_l.isascii():
                    # Word-boundary regex prevents short ASCII aliases like "ll" or "dl" matching inside words.
                    if re.search(rf"\b{re.escape(alias_l)}\b", q_lower):
                        score = max(score, 10.0 + len(alias_l) * 0.1)
                elif alias_l in q_lower:
                    score = max(score, 10.0 + len(alias_l) * 0.1)

            service_tokens = (_tokenize(" ".join(candidates) + " " + service.get("summary", ""))) - SERVICE_STOPWORDS
            overlap = len(q_tokens & service_tokens)
            if overlap:
                score += overlap * 1.5

            # Fuzzy match for common typos like "liceance" -> "licence" or "pasport" -> "passport"
            alias_tokens = _tokenize(" ".join(candidates)) - SERVICE_STOPWORDS
            for qt in q_tokens:
                if len(qt) < 4 or qt in alias_tokens:
                    continue
                best_ratio = max((SequenceMatcher(None, qt, at).ratio() for at in alias_tokens), default=0.0)
                if best_ratio >= 0.78:
                    score += 2.0 * best_ratio

            if score > best_score:
                best_score = score
                best_service = service

        return best_service if best_score >= 3.0 else None

    def detect_subtype(self, service: dict[str, Any], query: str) -> dict[str, Any]:
        """Pick the best matching subtype for a service, defaulting to the first subtype."""
        subtypes = service.get("subtypes", [])
        if not subtypes:
            raise ValueError(f"Service {service.get('id')} has no subtypes defined.")

        q_lower = query.lower()
        keyword_map = SUBTYPE_KEYWORDS.get(service["id"], {})

        for subtype in subtypes:
            sid = subtype["id"]
            for kw in keyword_map.get(sid, ()):
                if kw.isascii():
                    if re.search(rf"\b{re.escape(kw)}\b", q_lower):
                        return subtype
                elif kw in q_lower:
                    return subtype
            if subtype["name"].lower() in q_lower:
                return subtype

        return subtypes[0]

    def get_subtype(self, service: dict[str, Any], subtype_id: str | None) -> dict[str, Any]:
        """Fetch a specific subtype by ID, falling back to the first subtype."""
        subtypes = service.get("subtypes", [])
        if not subtypes:
            raise ValueError(f"Service {service.get('id')} has no subtypes defined.")
        if subtype_id:
            for st in subtypes:
                if st["id"] == subtype_id:
                    return st
        return subtypes[0]

    def get_documents_for_context(
        self,
        service: dict[str, Any],
        subtype_id: str | None = None,
        age: int | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Return the selected subtype and annotated document checklist."""
        subtype = self.get_subtype(service, subtype_id)
        docs: list[dict[str, Any]] = []

        for doc in subtype.get("documents", []):
            item = dict(doc)
            min_age = doc.get("min_age")
            if age is not None and min_age is not None:
                item["applicable_for_user"] = age >= min_age
            else:
                item["applicable_for_user"] = True
            docs.append(item)

        return subtype, docs

    def format_service_context(
        self,
        service: dict[str, Any],
        subtype_id: str | None = None,
        state: str | None = None,
        age: int | None = None,
    ) -> str:
        """Build concise, structured grounding context for LLM prompts."""
        subtype, docs = self.get_documents_for_context(service, subtype_id=subtype_id, age=age)
        lines = [
            f"Service: {service['name']}",
            f"Selected Category: {subtype['name']}",
            f"Official Portal: {service['portal_name']} ({service['official_url']})",
            f"Last Verified: {service.get('last_verified', 'N/A')}",
            f"User State/UT: {state or 'Not specified yet'}",
            f"User Age: {age if age is not None else 'Not specified yet'}",
            f"Eligibility: {subtype.get('eligibility', 'See official portal')}",
            f"Fees: {subtype.get('fees', 'See official portal')}",
            "",
            "Required & Conditional Documents:",
        ]
        for idx, doc in enumerate(docs, 1):
            req_label = "Mandatory" if doc.get("required") else f"Conditional ({doc.get('condition', 'If applicable')})"
            if not doc.get("applicable_for_user", True):
                req_label += " [Likely not required for user's age]"
            options = "; ".join(doc.get("accepted_options", []))
            lines.append(f"{idx}. {doc['name']} [{req_label}]")
            if options:
                lines.append(f"   Accepted options/alternatives: {options}")
            if doc.get("notes"):
                lines.append(f"   Note: {doc['notes']}")

        lines.append("")
        lines.append("Application Steps:")
        for idx, step in enumerate(subtype.get("steps", []), 1):
            lines.append(f"{idx}. {step}")

        if service.get("clarifying_questions"):
            lines.append("")
            lines.append("Helpful Clarifying Questions (ask only if not already known):")
            for q in service["clarifying_questions"]:
                lines.append(f"- {q}")

        lines.append("")
        lines.append(f"Disclaimer: {self.metadata.get('disclaimer', '')}")
        return "\n".join(lines)
