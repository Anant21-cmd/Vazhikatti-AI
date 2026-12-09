"""Unit tests for the local Citizen Toolkit (dependency solver, mismatch/scan check, state overlays, printable pack)."""

from __future__ import annotations

from io import BytesIO
from PIL import Image

from src.i18n import get_ui_strings
from src.knowledge_base import KnowledgeBase
from src.toolkit import (
    RESCUE_PLAYBOOKS,
    analyze_identity_mismatch,
    build_printable_pack_html,
    check_and_optimize_upload,
    get_state_overlay,
    solve_unlock_path,
)


def test_state_overlay_returns_tamil_nadu_and_none_for_unspecified() -> None:
    assert get_state_overlay(None) is None
    assert get_state_overlay("Not specified") is None
    tn = get_state_overlay("Tamil Nadu")
    assert tn is not None
    assert "VAO" in tn["verifying_chain"]
    assert "tnesevai.tn.gov.in" in tn["edistrict_url"]


def test_dependency_solver_finds_hof_unlock_chain() -> None:
    # User moved cities: has old Aadhaar + parent's Aadhaar + 10th cert, wants Driving Licence LL
    plan = solve_unlock_path(
        owned_doc_ids={"aadhaar_old_addr", "parent_aadhaar", "tenth_cert"},
        target_service_id="driving_license_ll",
        state="Tamil Nadu",
    )
    assert plan["status"] == "unlocked_chain"
    assert len(plan["steps"]) == 2
    assert plan["steps"][0].produces == "aadhaar_active"
    assert plan["steps"][1].produces == "driving_license_ll"


def test_dependency_solver_handles_direct_and_blocked() -> None:
    direct = solve_unlock_path({"aadhaar_active"}, "pan_instant")
    assert direct["status"] == "direct"
    assert len(direct["steps"]) == 1

    blocked = solve_unlock_path(set(), "passport_fresh")
    assert blocked["status"] == "blocked"
    assert len(blocked["missing_hints"]) >= 1


def test_identity_mismatch_flags_initials_and_year_only_dob() -> None:
    res = analyze_identity_mismatch(
        name_doc1="Karthik Subramanian",
        dob_doc1="2001",
        name_doc2="S. Karthik",
        dob_doc2="15/08/2001",
    )
    assert res["risk"] == "high"
    titles = [i["title"] for i in res["issues"]]
    assert "Abbreviated Initial vs Expanded Name" in titles
    assert "Year-Only DOB Detected" in titles

    clean = analyze_identity_mismatch(
        name_doc1="Ananya Rao",
        dob_doc1="15/08/2001",
        name_doc2="Ananya Rao",
        dob_doc2="15-08-2001",
    )
    assert clean["risk"] == "low"
    assert clean["issues"] == []


def test_local_upload_optimizer_compresses_to_sarathi_limit() -> None:
    img = Image.new("RGB", (800, 1000), color=(40, 110, 180))
    buf = BytesIO()
    img.save(buf, format="PNG")
    raw = buf.getvalue()

    result = check_and_optimize_upload(raw, "sarathi_photo")
    assert result["optimized_kb"] <= 20.0
    assert result["optimized_dims"][0] <= 280
    assert len(result["optimized_bytes"]) > 0


def test_printable_pack_and_rescue_playbooks() -> None:
    assert "passport_pv_adverse" in RESCUE_PLAYBOOKS
    kb = KnowledgeBase()
    svc = kb.get_service("driving_license")
    assert svc is not None
    sub, docs = kb.get_documents_for_context(svc, subtype_id="learners_licence", age=25)
    html_out = build_printable_pack_html(
        service=svc,
        subtype=sub,
        docs=docs,
        checked_map={"driving_license:learners_licence:age_proof": True},
        state="Tamil Nadu",
        age=25,
        ui=dict(get_ui_strings("en")),
    )
    assert "READY" in html_out
    assert "TN e-Sevai" in html_out
    assert "Proof of Age" in html_out



def test_life_event_orchestrator_roadmap_and_budget() -> None:
    from src.toolkit import build_life_event_roadmap

    roadmap = build_life_event_roadmap(
        "turned_18",
        owned_assets={"aadhaar_mobile", "tenth_cert"},
        state="Tamil Nadu",
    )
    assert roadmap["ready_now"] >= 3
    assert roadmap["total_fee_inr"] > 0
    statuses = {s["title"]: s["status"] for s in roadmap["steps"]}
    assert statuses["Verify Aadhaar Mobile OTP & Full DD/MM/YYYY DOB"] == "done"
    assert statuses["Get Free Instant e-PAN (Aadhaar OTP)"] == "ready"
    assert statuses["Upgrade to Permanent Driving Licence (after 30-day statutory wait)"] == "waiting"


def test_scam_shield_detects_phishing_and_fee_overcharge() -> None:
    from src.toolkit import verify_portal_or_message

    scam = verify_portal_or_message(
        "Urgent! Download parivahan-sewa.apk or visit https://parivahansewa-online.com and pay Rs 1500",
        service_id="driving_license",
    )
    assert scam["risk"] == "scam"
    assert "parivahansewa-online.com" in scam["suspicious_hits"]

    overcharge = verify_portal_or_message(
        "https://voters.eci.gov.in agent fee",
        service_id="voter_id",
        quoted_fee_inr=500,
    )
    assert overcharge["risk"] == "overcharge"

    safe = verify_portal_or_message("https://sarathi.parivahan.gov.in", service_id="driving_license", quoted_fee_inr=200)
    assert safe["risk"] == "safe"


def test_voice_command_ticks_and_unticks_multilingual_docs() -> None:
    from src.toolkit import apply_voice_command_to_checklist

    kb = KnowledgeBase()
    svc = kb.get_service("driving_license")
    assert svc is not None
    _, docs = kb.get_documents_for_context(svc, subtype_id="learners_licence", age=25)
    checked: dict[str, bool] = {}

    res_ta = apply_voice_command_to_checklist(
        "என்னிடம் ஆதார் கார்டு உள்ளது",
        docs=docs,
        service_id="driving_license",
        subtype_id="learners_licence",
        checked_map=checked,
    )
    assert res_ta["updated"] == ["Proof of Age", "Proof of Address"]
    assert checked["driving_license:learners_licence:age_proof"] is True
    assert checked["driving_license:learners_licence:address_proof"] is True
    assert "driving_license:learners_licence:photo_signature" not in checked

    res_neg = apply_voice_command_to_checklist(
        "I don't have electricity bill",
        docs=docs,
        service_id="driving_license",
        subtype_id="learners_licence",
        checked_map=checked,
    )
    assert res_neg["action"] == "unticked"
    assert checked["driving_license:learners_licence:address_proof"] is False



def test_all_states_and_toolkit_localization() -> None:
    import app
    from src.i18n import SUPPORTED_LANGUAGES, get_toolkit_strings

    for state in app.INDIAN_STATES:
        if state == "Not specified":
            assert get_state_overlay(state) is None
        else:
            ov = get_state_overlay(state)
            assert ov is not None
            assert ov["edistrict_url"].startswith("https://")
            assert ov["verifying_chain"]

    for lang in SUPPORTED_LANGUAGES:
        tk = get_toolkit_strings(lang.code)
        assert tk["roadmap_title"]
        assert tk["scam_title"]
        assert tk["rescue_title"]
        if lang.code != "en":
            assert tk["mode_roadmap"] != get_toolkit_strings("en")["mode_roadmap"]



def test_localized_toolkit_data_labels() -> None:
    from src.toolkit import (
        LIFE_EVENTS,
        LOCALIZED_HOUSEHOLD_ASSETS,
        LOCALIZED_LIFE_EVENT_TITLES,
        LOCALIZED_OWNABLE_DOCS,
        LOCALIZED_RESCUE_TITLES,
        LOCALIZED_TARGET_SERVICES,
        OWNABLE_DOCS,
        TARGET_SERVICES,
        get_localized_label,
    )

    for lang in ("ta", "hi"):
        assert set(LOCALIZED_LIFE_EVENT_TITLES[lang].keys()) == set(LIFE_EVENTS.keys())
        assert set(LOCALIZED_OWNABLE_DOCS[lang].keys()) == set(OWNABLE_DOCS.keys())
        assert set(LOCALIZED_TARGET_SERVICES[lang].keys()) == set(TARGET_SERVICES.keys())
        assert set(LOCALIZED_RESCUE_TITLES[lang].keys()) == set(RESCUE_PLAYBOOKS.keys())
        assert len(LOCALIZED_HOUSEHOLD_ASSETS[lang]) >= 8
    assert get_localized_label(LOCALIZED_LIFE_EVENT_TITLES, "ta", "turned_18", "fallback") != "fallback"
    assert get_localized_label(LOCALIZED_LIFE_EVENT_TITLES, "te", "turned_18", "fallback") == "fallback"


def test_localized_roadmap_unblocker_rescue_and_shield_content() -> None:
    from src.i18n import SUPPORTED_LANGUAGES, get_toolkit_strings
    from src.toolkit import (
        analyze_identity_mismatch,
        build_life_event_roadmap,
        get_localized_rescue_playbook,
        get_localized_upload_preset_label,
        verify_portal_or_message,
    )

    required_keys = (
        "badge_done",
        "badge_ready",
        "badge_wait",
        "roadmap_ready_summary",
        "owner_label",
        "need_first_label",
        "step_label",
        "need_any_label",
        "docs_ready_progress",
        "pf_no_mismatch",
        "pf_download_btn",
    )
    for lang in SUPPORTED_LANGUAGES:
        tk = get_toolkit_strings(lang.code)
        for key in required_keys:
            assert key in tk and tk[key]

    rm_ta = build_life_event_roadmap("turned_18", owned_assets=set(), state="Tamil Nadu", lang="ta")
    assert "நாள்" in rm_ta["steps"][0]["day"]
    assert "ஆதார்" in rm_ta["steps"][0]["title"]
    assert "தமிழ்நாடு" in rm_ta["state_overlay"]["edistrict_name"]

    rm_hi = build_life_event_roadmap("turned_18", owned_assets=set(), lang="hi")
    assert "दिन" in rm_hi["steps"][0]["day"]
    assert "आधार" in rm_hi["steps"][0]["title"]

    plan_ta = solve_unlock_path({"aadhaar_old_addr", "parent_aadhaar", "tenth_cert"}, "driving_license_ll", lang="ta")
    assert plan_ta["status"] == "unlocked_chain"
    assert "ஆதார்" in plan_ta["steps"][0].title
    blocked_ta = solve_unlock_path(set(), "driving_license_ll", lang="ta")
    assert blocked_ta["status"] == "blocked"
    assert "அடிப்படை" in blocked_ta["summary"]

    pb_ta = get_localized_rescue_playbook("passport_pv_adverse", lang="ta")
    assert "காவல்துறை" in pb_ta["title"]
    assert "passportindia.gov.in" in pb_ta["steps"][0]

    mismatch_ta = analyze_identity_mismatch("S. Karthik", "2001", "Karthik Subramanian", "15/08/2001", lang="ta")
    assert mismatch_ta["risk"] == "high"
    assert any("முதலெழுத்து" in item["title"] or "ஆண்டு" in item["title"] for item in mismatch_ta["issues"])

    scam_ta = verify_portal_or_message("https://parivahansewa-online.com", service_id="driving_license", lang="ta")
    assert scam_ta["risk"] == "scam"
    assert "போலி" in scam_ta["findings"][0]
    assert "சாரதி" in get_localized_upload_preset_label("sarathi_photo", "ta")
