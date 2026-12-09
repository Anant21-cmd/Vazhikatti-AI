"""Deterministic citizen toolkit: document dependency solver, local scan/mismatch checker, state overlays, rescue flows, and printable CSC packs."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from difflib import SequenceMatcher
import html
from io import BytesIO
import re
from typing import Any
from urllib.parse import urlparse

from PIL import Image, ImageOps


# ---------------- 1. HYPER-LOCAL STATE OVERLAYS ----------------

STATE_OVERLAYS: dict[str, dict[str, Any]] = {
    "Tamil Nadu": {
        "edistrict_name": "TN e-Sevai / e-District",
        "edistrict_url": "https://www.tnesevai.tn.gov.in",
        "verifying_chain": "VAO (Village Administrative Officer) -> RI (Revenue Inspector) -> Tahsildar",
        "domicile_rule": "Nativity / Residence Certificate generally requires 5+ years of continuous residence proof in Tamil Nadu (school TC, ration card, or voter/utility history).",
        "fee_note": "e-Sevai CSC service charge is typically ₹60 per certificate.",
        "rto_note": "TN RTOs support Aadhaar-based contactless Learner's Licence on Sarathi.",
    },
    "Maharashtra": {
        "edistrict_name": "Aaple Sarkar (MahaOnline)",
        "edistrict_url": "https://aaplesarkar.mahaonline.gov.in",
        "verifying_chain": "Talathi / Gramsevak -> Circle Officer -> Tehsildar / Naib Tehsildar",
        "domicile_rule": "Maharashtra Age, Nationality & Domicile Certificate commonly requires 15 years of residence proof in Maharashtra (or birth in Maharashtra + school records).",
        "fee_note": "Portal + Maha e-Seva Kendra fee is typically ₹33.60–₹57.20.",
        "rto_note": "MH RTOs use Sarathi faceless LL; Caste Validity (Barti/Bartti) is separate from Caste Certificate for education/jobs.",
    },
    "Uttar Pradesh": {
        "edistrict_name": "e-District UP / e-Sathi",
        "edistrict_url": "https://edistrict.up.gov.in",
        "verifying_chain": "Lekhpal -> Kanoongo -> Tehsildar / SDM",
        "domicile_rule": "UP Niwas Praman Patra requires residence proof + Lekhpal report; self-certified declaration format is mandatory on e-District.",
        "fee_note": "Citizen e-Sathi portal fee is ₹15; CSC Jan Seva Kendra charge is ~₹30.",
        "rto_note": "UP RTOs support Aadhaar e-KYC faceless LL and slotless renewal.",
    },
    "Karnataka": {
        "edistrict_name": "Seva Sindhu / Nadakacheri (Atalji Janasnehi)",
        "edistrict_url": "https://sevasindhu.karnataka.gov.in",
        "verifying_chain": "Village Accountant (VA) -> Revenue Inspector -> Tahsildar",
        "domicile_rule": "Karnataka Domicile/Residence Certificate generally requires 6–10 years of residence/education proof (varies by scheme/CET quota).",
        "fee_note": "Nadakacheri / Karnataka One fee is typically ₹25–₹40.",
        "rto_note": "KA RTOs use Sarathi Parivahan + Seva Sindhu integration.",
    },
    "Delhi (NCT)": {
        "edistrict_name": "e-District Delhi",
        "edistrict_url": "https://edistrict.delhigovt.nic.in",
        "verifying_chain": "Patwari / Tehsildar -> SDM (Sub-Divisional Magistrate)",
        "domicile_rule": "Delhi Domicile Certificate requires continuous 3 years of residence proof in NCT of Delhi (year-by-year bills/passbook/school records).",
        "fee_note": "e-District Delhi portal certificate applications are generally free (₹0) online.",
        "rto_note": "Delhi Transport Dept supports faceless online DL services via Sarathi Aadhaar e-KYC.",
    },
    "Kerala": {
        "edistrict_name": "e-District Kerala / Akshaya",
        "edistrict_url": "https://edistrict.kerala.gov.in",
        "verifying_chain": "Village Officer -> Tahsildar",
        "domicile_rule": "Nativity / Residence Certificate in Kerala is issued by the Village Office based on birth or residence history + Ration Card.",
        "fee_note": "Akshaya centre service charges are typically ₹15–₹35.",
        "rto_note": "Kerala MVD uses Sarathi Parivahan with Aadhaar e-KYC.",
    },
    "West Bengal": {
        "edistrict_name": "WB e-District 2.0",
        "edistrict_url": "https://edistrict.wb.gov.in",
        "verifying_chain": "BDO / SDO -> DM / ADM (for caste/domicile)",
        "domicile_rule": "WB Domicile (Proforma A1/A2/B) often requires 10 years of residence in West Bengal as on Dec 31 of the preceding year.",
        "fee_note": "Portal application is typically free (₹0) or minimal Bangla Sahayata Kendra (BSK) assistance.",
        "rto_note": "WB Transport uses Sarathi Parivahan.",
    },
    "Gujarat": {
        "edistrict_name": "Digital Gujarat",
        "edistrict_url": "https://www.digitalgujarat.gov.in",
        "verifying_chain": "Talati-cum-Mantri -> Mamlatdar / TDO",
        "domicile_rule": "Gujarat Domicile Certificate typically requires 10 years of continuous residence proof in Gujarat.",
        "fee_note": "Digital Gujarat / e-Gram fee is typically ₹20–₹50.",
        "rto_note": "Gujarat RTOs use Sarathi Parivahan with Aadhaar e-KYC.",
    },
    "Telangana": {
        "edistrict_name": "MeeSeva Telangana",
        "edistrict_url": "https://ts.meeseva.telangana.gov.in",
        "verifying_chain": "VRO / Mandal Revenue Inspector -> Tahsildar (MRO)",
        "domicile_rule": "Telangana Residence / Local Status Certificate typically requires 4–7 years of study/residence in the district.",
        "fee_note": "MeeSeva service charge is typically ₹35–₹45.",
        "rto_note": "Note: Telangana uses its own Transport Portal (transport.telangana.gov.in) in addition to central Parivahan links.",
    },
    "Andhra Pradesh": {
        "edistrict_name": "AP Meeseva / Grama Ward Sachivalayam",
        "edistrict_url": "https://vswsonline.ap.gov.in",
        "verifying_chain": "VRO -> Mandal Revenue Inspector -> Tahsildar (MRO)",
        "domicile_rule": "AP Residence Certificate requires local study/residence proof verified at Village/Ward Sachivalayam.",
        "fee_note": "Sachivalayam / MeeSeva fee is typically ₹35–₹45.",
        "rto_note": "AP Transport uses Sarathi / AP Transport e-Pragati flows.",
    },
    "Bihar": {
        "edistrict_name": "RTPS Bihar (ServicePlus)",
        "edistrict_url": "https://serviceonline.bihar.gov.in",
        "verifying_chain": "Rajaswa Karamchari -> Circle Officer (CO) / BDO -> SDO",
        "domicile_rule": "Bihar Niwas Praman Patra (Residence) is issued online via RTPS ServicePlus with 10-day SLA.",
        "fee_note": "RTPS online portal fee is free (₹0) for citizens.",
        "rto_note": "Bihar DTOs use Sarathi Parivahan.",
    },
    "Rajasthan": {
        "edistrict_name": "e-Mitra Rajasthan",
        "edistrict_url": "https://emitra.rajasthan.gov.in",
        "verifying_chain": "Patwari -> Tehsildar / SDO",
        "domicile_rule": "Rajasthan Bonafide Residence (Mool Niwas) requires Jan Aadhaar / Aadhaar + 10-year residence proof.",
        "fee_note": "e-Mitra service fee is typically ₹30–₹50.",
        "rto_note": "Rajasthan RTOs use Sarathi Parivahan.",
    },
    "Madhya Pradesh": {
        "edistrict_name": "MP e-District / Lok Seva Kendra",
        "edistrict_url": "https://mpedistrict.gov.in",
        "verifying_chain": "Patwari -> Tehsildar / Naib Tehsildar",
        "domicile_rule": "MP Niwasi Praman Patra typically requires 10 years of residence or 3 years of schooling/property in MP.",
        "fee_note": "Lok Seva Kendra fee is typically ₹30–₹40 (free via citizen login).",
        "rto_note": "MP RTOs use Sarathi Parivahan.",
    },
    "Haryana": {
        "edistrict_name": "Saral Haryana (Antyodaya-SARAL)",
        "edistrict_url": "https://saralharyana.gov.in",
        "verifying_chain": "Patwari -> Tehsildar (with Parivar Pehchan Patra / PPP)",
        "domicile_rule": "Haryana Resident Certificate requires Family ID (PPP) + 15 years residence or State schooling.",
        "fee_note": "Saral portal service fee is typically ₹10–₹30.",
        "rto_note": "Haryana RTOs use Sarathi Parivahan.",
    },
    "Punjab": {
        "edistrict_name": "e-Sewa Punjab / Connect Punjab",
        "edistrict_url": "https://esewa.punjab.gov.in",
        "verifying_chain": "Patwari -> Tehsildar / Naib Tehsildar",
        "domicile_rule": "Punjab Residence Certificate requires 5+ years of residence proof or property/schooling in Punjab.",
        "fee_note": "Sewa Kendra facilitation fee is typically ₹50–₹85.",
        "rto_note": "Punjab RTOs use Sarathi Parivahan.",
    },
    "Odisha": {
        "edistrict_name": "e-District Odisha",
        "edistrict_url": "https://edistrict.odisha.gov.in",
        "verifying_chain": "RI (Revenue Inspector) -> Tahsildar",
        "domicile_rule": "Odisha Resident/Nativity Certificate commonly requires 15 years of continuous residence or parental nativity.",
        "fee_note": "Citizen portal fee is free (₹0) to ₹30 at Mo Seba Kendra.",
        "rto_note": "Odisha RTOs use Sarathi Parivahan.",
    },
    "Assam": {
        "edistrict_name": "Sewa Setu Assam (RTPS)",
        "edistrict_url": "https://rtps.assam.gov.in",
        "verifying_chain": "Lat Mandal -> Circle Officer -> DC / ADC (for PRC)",
        "domicile_rule": "Assam Permanent Residence Certificate (PRC) requires 20+ years residence / land & electoral roll proof.",
        "fee_note": "Sewa Setu online fee is typically ₹30–₹50.",
        "rto_note": "Assam DTOs use Sarathi Parivahan.",
    },
    "Jharkhand": {
        "edistrict_name": "Jharsewa (e-District Jharkhand)",
        "edistrict_url": "https://jharsewa.jharkhand.gov.in",
        "verifying_chain": "Karamchari -> Circle Inspector -> Circle Officer (CO) -> SDO",
        "domicile_rule": "Jharkhand Local Resident Certificate follows State 1932/1985/residential cut-off norms.",
        "fee_note": "Pragya Kendra / portal fee is typically ₹30–₹50.",
        "rto_note": "Jharkhand DTOs use Sarathi Parivahan.",
    },
    "Chhattisgarh": {
        "edistrict_name": "CG e-District",
        "edistrict_url": "https://edistrict.cgstate.gov.in",
        "verifying_chain": "Patwari -> Tehsildar",
        "domicile_rule": "Chhattisgarh Niwas Praman Patra typically requires 15 years residence or State education.",
        "fee_note": "Choice Centre fee is typically ₹30.",
        "rto_note": "CG RTOs use Sarathi Parivahan.",
    },
    "Uttarakhand": {
        "edistrict_name": "Apuni Sarkar Uttarakhand",
        "edistrict_url": "https://eservices.uk.gov.in",
        "verifying_chain": "Patwari / Lekhpal -> Tehsildar -> SDM",
        "domicile_rule": "Uttarakhand Permanent Residence (Sthai Niwas) typically requires 15 years continuous residence.",
        "fee_note": "Apuni Sarkar portal fee is typically ₹30.",
        "rto_note": "Uttarakhand RTOs use Sarathi Parivahan.",
    },
    "Himachal Pradesh": {
        "edistrict_name": "e-District Himachal Pradesh",
        "edistrict_url": "https://edistrict.hp.gov.in",
        "verifying_chain": "Patwari -> Tehsildar / Naib Tehsildar",
        "domicile_rule": "Himachal Bonafide Certificate typically requires 15–20 years continuous residence in HP.",
        "fee_note": "Lok Mitra Kendra fee is typically ₹20–₹40.",
        "rto_note": "HP RTOs use Sarathi Parivahan.",
    },
    "Jammu & Kashmir": {
        "edistrict_name": "Jan Sugam J&K (e-Unnat)",
        "edistrict_url": "https://jansugam.jk.gov.in",
        "verifying_chain": "Patwari -> Tehsildar",
        "domicile_rule": "J&K Domicile Certificate requires 15 years residence or 7 years + Class 10/12 exam in J&K (or PRC).",
        "fee_note": "Online portal application is free (₹0) to ₹10.",
        "rto_note": "J&K RTOs use Sarathi Parivahan.",
    },
    "Goa": {
        "edistrict_name": "Goa Online",
        "edistrict_url": "https://goaonline.gov.in",
        "verifying_chain": "Talathi -> Mamlatdar",
        "domicile_rule": "Goa Residence Certificate commonly requires 15 years continuous residence proof.",
        "fee_note": "Goa Online portal fee is typically ₹20–₹50.",
        "rto_note": "Goa RTOs use Sarathi Parivahan.",
    },
    "Chandigarh": {
        "edistrict_name": "e-Sampark Chandigarh",
        "edistrict_url": "https://sampark.chd.nic.in",
        "verifying_chain": "Tehsildar / SDM (UT Administration)",
        "domicile_rule": "Chandigarh Residence Certificate requires 5+ years residence proof in UT Chandigarh.",
        "fee_note": "e-Sampark fee is typically ₹30–₹50.",
        "rto_note": "Chandigarh RLA uses Sarathi Parivahan.",
    },
    "Puducherry": {
        "edistrict_name": "e-District Puducherry",
        "edistrict_url": "https://edistrict.py.gov.in",
        "verifying_chain": "VAO -> Revenue Inspector -> Tahsildar",
        "domicile_rule": "Puducherry Residence/Nativity Certificate generally requires 5 continuous years of residence.",
        "fee_note": "Common Service Centre fee is typically ₹25–₹50.",
        "rto_note": "Puducherry Transport Dept uses Sarathi Parivahan.",
    },
}

DEFAULT_SERVICEPLUS_OVERLAY: dict[str, Any] = {
    "edistrict_name": "State ServicePlus / e-District",
    "edistrict_url": "https://serviceonline.gov.in",
    "verifying_chain": "Local Revenue Officer (Patwari / Mandal / VAO) -> Tehsildar / SDM",
    "domicile_rule": "Residence/Domicile years vary by State/UT (commonly 3–15 years); check your State ServicePlus portal.",
    "fee_note": "Official portal/CSC fees are typically ₹0–₹100.",
    "rto_note": "Uses Parivahan Sarathi (sarathi.parivahan.gov.in) for DL services.",
}


def get_state_overlay(state: str | None, lang: str = "en") -> dict[str, Any] | None:
    """Return structured State/UT portal, officer chain, and rule overlay."""
    if not state or state == "Not specified":
        return None
    base = dict(STATE_OVERLAYS.get(state, DEFAULT_SERVICEPLUS_OVERLAY))
    if lang in LOCALIZED_STATE_OVERLAYS:
        loc_map = LOCALIZED_STATE_OVERLAYS[lang]
        if state in loc_map:
            base.update(loc_map[state])
        elif state not in STATE_OVERLAYS and "__default__" in loc_map:
            base.update(loc_map["__default__"])
    return base


# ---------------- 2. CROSS-SERVICE DOCUMENT DEPENDENCY SOLVER ----------------

OWNABLE_DOCS: dict[str, str] = {
    "aadhaar_active": "Aadhaar Card (with active mobile OTP)",
    "aadhaar_old_addr": "Aadhaar Card (mobile linked, old address)",
    "parent_aadhaar": "Parent's / Spouse's Aadhaar (current address)",
    "tenth_cert": "Class 10th / SSC Marksheet",
    "birth_cert": "Birth Certificate",
    "pan_card": "PAN Card",
    "voter_id": "Voter ID (EPIC)",
    "utility_bill": "Electricity / Water / Gas Bill (own name, <3 months)",
    "rent_agreement": "Registered Rent Agreement",
    "bank_passbook": "Scheduled Bank Passbook (with photo & address)",
    "ration_card": "Ration Card",
    "passport": "Indian Passport",
    "learners_licence": "Valid Learner's Licence (30+ days old)",
}

TARGET_SERVICES: dict[str, str] = {
    "driving_license_ll": "Driving Licence (Learner's Licence)",
    "driving_license_dl": "Permanent Driving Licence",
    "passport_fresh": "Indian Passport (Fresh Adult)",
    "pan_instant": "Instant e-PAN / PAN Card",
    "voter_new": "Voter ID (Form 6)",
    "aadhaar_addr": "Aadhaar Address Update",
    "income_cert": "State Income Certificate",
}


@dataclass(frozen=True)
class UnlockAction:
    """Directed transition in the Indian government document dependency graph."""

    produces: str
    title: str
    portal: str
    requires_any_groups: tuple[tuple[str, ...], ...]
    cost_and_time: str
    tip: str


UNLOCK_ACTIONS: tuple[UnlockAction, ...] = (
    # Unlock Aadhaar current address via Head-of-Family (HoF) or own POA
    UnlockAction(
        produces="aadhaar_active",
        title="Update Aadhaar Address via Head-of-Family (HoF)",
        portal="myaadhaar.uidai.gov.in",
        requires_any_groups=(
            ("aadhaar_old_addr",),
            ("parent_aadhaar",),
            ("birth_cert", "ration_card", "tenth_cert", "passport"),
        ),
        cost_and_time="₹75 · ~5–10 days online",
        tip="If you moved and have no bills in your name, your parent/spouse approves your address update online via OTP.",
    ),
    UnlockAction(
        produces="aadhaar_active",
        title="Update Aadhaar Address using Utility Bill / Rent / Bank Passbook",
        portal="myaadhaar.uidai.gov.in",
        requires_any_groups=(
            ("aadhaar_old_addr",),
            ("utility_bill", "rent_agreement", "bank_passbook", "voter_id", "passport"),
        ),
        cost_and_time="₹75 · ~5–10 days online",
        tip="Once Aadhaar has your current address + mobile OTP, it unlocks faceless LL, Instant e-PAN, Voter ID, and Passport.",
    ),
    UnlockAction(
        produces="pan_instant",
        title="Get Free Instant e-PAN (Aadhaar e-KYC)",
        portal="incometax.gov.in",
        requires_any_groups=(("aadhaar_active",),),
        cost_and_time="Free (₹0) · ~10 minutes",
        tip="Zero physical uploads needed if Aadhaar has full DOB + active mobile.",
    ),
    UnlockAction(
        produces="pan_card",
        title="Apply for Physical PAN Card (Form 49A)",
        portal="onlineservices.nsdl.com",
        requires_any_groups=(
            ("aadhaar_active", "voter_id", "passport"),
            ("tenth_cert", "birth_cert", "aadhaar_active"),
            ("utility_bill", "bank_passbook", "aadhaar_active", "rent_agreement"),
        ),
        cost_and_time="₹101–₹107 · ~10–15 days",
        tip="Aadhaar alone satisfies Identity, Address, and DOB proof together.",
    ),
    UnlockAction(
        produces="voter_new",
        title="Register for Voter ID (Form 6)",
        portal="voters.eci.gov.in",
        requires_any_groups=(
            ("birth_cert", "tenth_cert", "aadhaar_active", "pan_card", "passport"),
            ("aadhaar_active", "utility_bill", "bank_passbook", "passport", "rent_agreement"),
        ),
        cost_and_time="Free (₹0) · BLO verification ~2–4 weeks",
        tip="Once issued, e-EPIC also acts as an address proof for Passport/DL.",
    ),
    UnlockAction(
        produces="driving_license_ll",
        title="Apply for Faceless Learner's Licence (LL)",
        portal="sarathi.parivahan.gov.in",
        requires_any_groups=(
            ("aadhaar_active", "tenth_cert", "birth_cert", "pan_card", "passport"),
            ("aadhaar_active", "voter_id", "utility_bill", "rent_agreement", "bank_passbook", "passport"),
        ),
        cost_and_time="₹150–₹200 · Same-day online LL test",
        tip="With active Aadhaar mobile OTP, you skip the RTO visit for LL.",
    ),
    UnlockAction(
        produces="driving_license_dl",
        title="Upgrade Learner's Licence to Permanent DL",
        portal="sarathi.parivahan.gov.in",
        requires_any_groups=(
            ("learners_licence",),
            ("aadhaar_active", "passport", "voter_id"),
        ),
        cost_and_time="₹700 approx. · Hold LL for 30+ days first",
        tip="Must wait at least 30 days after LL issue before booking the RTO driving test.",
    ),
    UnlockAction(
        produces="passport_fresh",
        title="Apply for Fresh Indian Passport (Adult)",
        portal="passportindia.gov.in",
        requires_any_groups=(
            ("birth_cert", "tenth_cert", "pan_card", "aadhaar_active", "voter_id"),
            ("aadhaar_active", "utility_bill", "bank_passbook", "voter_id", "rent_agreement"),
        ),
        cost_and_time="₹2,500 Normal · PSK appointment + Police Verification",
        tip="Adding 10th Marksheet qualifies you for Non-ECR (ECNR) status automatically.",
    ),
    UnlockAction(
        produces="income_cert",
        title="Apply for State Income Certificate",
        portal="serviceonline.gov.in / State e-District",
        requires_any_groups=(
            ("aadhaar_active", "voter_id", "ration_card"),
        ),
        cost_and_time="₹15–₹100 · ~7–15 days (Tehsildar verification)",
        tip="Attach signed Income Self-Declaration + Ration Card / Salary Slip.",
    ),
)

# Equivalences so satisfying a target also counts if the user already holds it
EQUIVALENCE_MAP: dict[str, tuple[str, ...]] = {
    "pan_instant": ("pan_card",),
    "aadhaar_addr": ("aadhaar_active",),
    "voter_new": ("voter_id",),
    "passport_fresh": ("passport",),
}


def _action_ready(action: UnlockAction, docs: set[str]) -> bool:
    return all(any(opt in docs for opt in group) for group in action.requires_any_groups)


def _localize_unlock_action(action: UnlockAction, lang: str) -> UnlockAction:
    loc = LOCALIZED_UNLOCK_ACTIONS.get(lang, {}).get(action.title)
    if not loc:
        return action
    return UnlockAction(
        produces=action.produces,
        title=loc["title"],
        portal=action.portal,
        requires_any_groups=action.requires_any_groups,
        cost_and_time=loc["cost_and_time"],
        tip=loc["tip"],
    )


def solve_unlock_path(
    owned_doc_ids: set[str],
    target_service_id: str,
    state: str | None = None,
    lang: str = "en",
) -> dict[str, Any]:
    """Find whether the user can apply directly or the shortest multi-step document unlock chain."""
    initial = set(owned_doc_ids)
    # Also treat pan_card -> pan_instant and driving_license_ll -> learners_licence equivalently during planning
    if "pan_card" in initial:
        initial.add("pan_instant")

    target_label = get_localized_label(
        LOCALIZED_TARGET_SERVICES,
        lang,
        target_service_id,
        TARGET_SERVICES.get(target_service_id, target_service_id),
    )

    direct_equivalents = (target_service_id, *EQUIVALENCE_MAP.get(target_service_id, ()))
    if any(eq in initial for eq in direct_equivalents):
        already_msg = {
            "ta": f"உங்களிடம் ஏற்கனவே {target_label} உள்ளது.",
            "hi": f"आपके पास पहले से {target_label} मौजूद है।",
        }.get(lang, f"You already have {target_label}.")
        return {
            "status": "already_held",
            "steps": [],
            "missing_hints": [],
            "summary": already_msg,
        }

    # BFS over unlocked document sets (small finite graph: <= 15 nodes)
    queue: deque[tuple[frozenset[str], list[UnlockAction]]] = deque([(frozenset(initial), [])])
    visited: set[frozenset[str]] = {frozenset(initial)}

    while queue:
        current_docs, path = queue.popleft()
        if len(path) >= 4:
            continue
        for action in UNLOCK_ACTIONS:
            if action.produces in current_docs:
                continue
            if not _action_ready(action, set(current_docs)):
                continue
            next_set = set(current_docs)
            next_set.add(action.produces)
            if action.produces == "driving_license_ll":
                next_set.add("learners_licence")
            if action.produces == "pan_instant":
                next_set.add("pan_card")

            new_path = [*path, action]
            if action.produces == target_service_id:
                overlay = get_state_overlay(state, lang=lang)
                localized_steps = [_localize_unlock_action(s, lang) for s in new_path]
                direct_msg = {
                    "ta": "இப்போதே நேரடியாக விண்ணப்பிக்கலாம்!",
                    "hi": "आप अभी सीधे आवेदन कर सकते हैं!",
                }.get(lang, "You can apply directly right now!")
                chain_msg = {
                    "ta": f"உங்களிடம் உள்ள ஆவணங்களை வைத்து {len(new_path)}-படி சட்டப்பூர்வ வழி கண்டறியப்பட்டது.",
                    "hi": f"आपके मौजूदा दस्तावेज़ों से {len(new_path)}-चरणीय कानूनी मार्ग मिला।",
                }.get(lang, f"Found a {len(new_path)}-step legal unlock chain using what you already have.")
                return {
                    "status": "direct" if len(new_path) == 1 else "unlocked_chain",
                    "steps": localized_steps,
                    "missing_hints": [],
                    "state_overlay": overlay,
                    "summary": direct_msg if len(new_path) == 1 else chain_msg,
                }

            frozen = frozenset(next_set)
            if frozen not in visited:
                visited.add(frozen)
                queue.append((frozen, new_path))

    # Could not reach target with owned docs; identify missing requirement groups for target
    or_sep = {"ta": " அல்லது ", "hi": " या "}.get(lang, " OR ")
    missing_hints: list[str] = []
    for action in UNLOCK_ACTIONS:
        if action.produces != target_service_id:
            continue
        for group in action.requires_any_groups:
            if not any(opt in initial for opt in group):
                labels = or_sep.join(
                    get_localized_label(LOCALIZED_OWNABLE_DOCS, lang, opt, OWNABLE_DOCS.get(opt, opt))
                    for opt in group
                )
                missing_hints.append(labels)
        if missing_hints:
            break

    blocked_msg = {
        "ta": "இந்த சேவையைத் தொடங்க குறைந்தது ஒரு அடிப்படை ஆவணம் தேவை.",
        "hi": "इस सेवा को शुरू करने के लिए कम से कम एक आधारभूत दस्तावेज़ आवश्यक है।",
    }.get(lang, "Need at least one foundational document before unlocking this service.")
    return {
        "status": "blocked",
        "steps": [],
        "missing_hints": missing_hints,
        "summary": blocked_msg,
    }


# ---------------- 3. LOCAL NAME / DOB MISMATCH & SCAN SPEC CHECKER ----------------

def _normalize_tokens(name: str) -> list[str]:
    cleaned = re.sub(r"[^a-z\s]", " ", name.lower())
    return [t for t in cleaned.split() if t]


def _normalize_dob(dob_str: str) -> tuple[str, bool]:
    """Return (YYYY-MM-DD or YYYY, has_full_date)."""
    s = dob_str.strip()
    if not s:
        return "", False
    # DD/MM/YYYY or DD-MM-YYYY
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return f"{y:04d}-{mo:02d}-{d:02d}", True
    # YYYY-MM-DD
    m_iso = re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", s)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        return f"{y:04d}-{mo:02d}-{d:02d}", True
    # Year only (common on old Aadhaar cards)
    m_yr = re.fullmatch(r"(\d{4})", s)
    if m_yr:
        return m_yr.group(1), False
    return s, False


def analyze_identity_mismatch(
    name_doc1: str,
    dob_doc1: str,
    name_doc2: str,
    dob_doc2: str,
    lang: str = "en",
) -> dict[str, Any]:
    """Detect Indian portal rejection risks across two documents (runs 100% locally)."""
    issues: list[dict[str, str]] = []

    t1 = _normalize_tokens(name_doc1)
    t2 = _normalize_tokens(name_doc2)
    n1s, n2s = name_doc1.strip(), name_doc2.strip()
    d1s, d2s = dob_doc1.strip(), dob_doc2.strip()

    if t1 and t2:
        if t1 != t2:
            initials1 = [x for x in t1 if len(x) == 1]
            initials2 = [x for x in t2 if len(x) == 1]
            if initials1 or initials2:
                issues.append(
                    {
                        "severity": "high",
                        "title": {
                            "ta": "சுருக்கிய முதலெழுத்து (Initial) vs விரிவாக்கப்பட்ட பெயர்",
                            "hi": "संक्षिप्त इनिशियल बनाम पूरा नाम अंतर",
                        }.get(lang, "Abbreviated Initial vs Expanded Name"),
                        "detail": {
                            "ta": f"'{n1s}' vs '{n2s}': பாஸ்போர்ட் சேவா, பான் மற்றும் ஆதார் e-KYC ஆகியவை சுருக்கிய இனிஷியல்களை (எ.கா. 'S. Karthik' vs 'Karthik Subramanian') நிராகரிக்க வாய்ப்புள்ளது.",
                            "hi": f"'{n1s}' बनाम '{n2s}': पासपोर्ट सेवा, पैन और आधार e-KYC अक्सर संक्षिप्त इनिशियल को अस्वीकार कर देते हैं।",
                        }.get(
                            lang,
                            f"'{n1s}' vs '{n2s}': Passport Seva, PAN, and Aadhaar e-KYC often reject abbreviated initials (e.g., 'S. Karthik' vs 'Karthik Subramanian').",
                        ),
                        "fix": {
                            "ta": "ஆதார்/பானில் இனிஷியலை ஒரே மாதிரியாக விரிவாக்கவும் அல்லது PSK நேர்காணலுக்கு முன் Gazette / Annexure E எடுத்துச் செல்லவும்.",
                            "hi": "आधार/पैन में इनिशियल को एक समान पूरा नाम करवाएं या PSK अपॉइंटमेंट से पहले गजट / Annexure E साथ रखें।",
                        }.get(
                            lang,
                            "Expand initials consistently across Aadhaar/PAN or carry Gazette/Annexure E before PSK appointment.",
                        ),
                    }
                )
            elif sorted(t1) == sorted(t2):
                issues.append(
                    {
                        "severity": "medium",
                        "title": {
                            "ta": "முதல் பெயர் / குடும்பப் பெயர் வரிசை மாற்றம்",
                            "hi": "प्रथम नाम और उपनाम का क्रम बदला हुआ है",
                        }.get(lang, "First / Surname Order Swap"),
                        "detail": {
                            "ta": f"சொற்கள் பொருந்துகின்றன ஆனால் வரிசை மாறியுள்ளது ('{n1s}' vs '{n2s}').",
                            "hi": f"शब्द समान हैं लेकिन क्रम अलग है ('{n1s}' बनाम '{n2s}')।",
                        }.get(lang, f"Tokens match but order differs ('{n1s}' vs '{n2s}')."),
                        "fix": {
                            "ta": "பாஸ்போர்ட் & பான் படிவங்களில் First/Middle/Last பெயர் வரிசையை கவனமாகப் பொருத்தவும்.",
                            "hi": "पासपोर्ट व पैन फॉर्म में First/Middle/Last नाम का क्रम बिल्कुल समान भरें।",
                        }.get(lang, "Match First/Middle/Last name order carefully on Passport & PAN forms."),
                    }
                )
            else:
                ratio = SequenceMatcher(None, " ".join(t1), " ".join(t2)).ratio()
                if ratio >= 0.72:
                    issues.append(
                        {
                            "severity": "high",
                            "title": {
                                "ta": "சிறிய எழுத்துப்பிழை / ஒலிபெயர்ப்பு வேறுபாடு",
                                "hi": "मामूली वर्तनी (स्पेलिंग) अंतर",
                            }.get(lang, "Minor Spelling / Transliteration Variation"),
                            "detail": {
                                "ta": f"பெயர்கள் {int(ratio * 100)}% ஒத்துப்போகின்றன, ஆனால் எழுத்துக்கள் வேறுபடுகின்றன. ஆதார்-பான் இணைப்புக்கு எழுத்து-எழுத்தாகப் பொருந்த வேண்டும்.",
                                "hi": f"नाम {int(ratio * 100)}% मिलते हैं, पर अक्षर अलग हैं। आधार-पैन लिंकिंग के लिए अक्षरशः समान नाम जरूरी है।",
                            }.get(
                                lang,
                                f"Names look similar ({int(ratio * 100)}% match) but differ character-by-character. Automated Aadhaar-PAN linking and e-KYC require exact spelling.",
                            ),
                            "fix": {
                                "ta": "இரண்டிலும் எழுத்துக்கள் சரியாகப் பொருந்தும்படி ஆதார் அல்லது பானை முதலில் புதுப்பிக்கவும்.",
                                "hi": "पहले आधार या पैन की स्पेलिंग ठीक कराएं ताकि दोनों अक्षरशः समान हों।",
                            }.get(lang, "Update Aadhaar or PAN spelling first so both match character-for-character."),
                        }
                    )
                else:
                    issues.append(
                        {
                            "severity": "high",
                            "title": {
                                "ta": "பெரிய பெயர் வேறுபாடு",
                                "hi": "नाम में बड़ा अंतर",
                            }.get(lang, "Major Name Mismatch"),
                            "detail": {
                                "ta": f"'{n1s}' மற்றும் '{n2s}' ஆகியவை பெரிதும் வேறுபடுகின்றன.",
                                "hi": f"'{n1s}' और '{n2s}' में काफी अंतर है।",
                            }.get(lang, f"'{n1s}' and '{n2s}' differ significantly."),
                            "fix": {
                                "ta": "ஒரு ஆவணத்தைத் திருத்தவும் அல்லது Gazette அறிவிப்பு / திருமணச் சான்றிதழ் பெறவும்.",
                                "hi": "एक दस्तावेज़ को अपडेट करें या गजट नोटिफिकेशन / विवाह प्रमाण पत्र प्राप्त करें।",
                            }.get(lang, "Update one document or obtain a Gazette Notification / Marriage Certificate (if post-marriage)."),
                        }
                    )

    norm_d1, full1 = _normalize_dob(dob_doc1)
    norm_d2, full2 = _normalize_dob(dob_doc2)

    if norm_d1 and norm_d2:
        if (not full1 or not full2) and norm_d1[:4] == norm_d2[:4]:
            issues.append(
                {
                    "severity": "high",
                    "title": {
                        "ta": "ஆண்டு மட்டும் உள்ள பிறந்த தேதி கண்டறியப்பட்டது",
                        "hi": "केवल जन्म वर्ष (YYYY) पाया गया",
                    }.get(lang, "Year-Only DOB Detected"),
                    "detail": {
                        "ta": "ஒரு ஆவணத்தில் முழு DD/MM/YYYY தேதிக்குப் பதிலாக பிறந்த ஆண்டு (YYYY) மட்டுமே உள்ளது.",
                        "hi": "एक दस्तावेज़ में पूरे DD/MM/YYYY के बजाय केवल जन्म वर्ष (YYYY) दर्ज है।",
                    }.get(lang, "One document only has Birth Year (YYYY) instead of full DD/MM/YYYY."),
                    "fix": {
                        "ta": "பாஸ்போர்ட், சாரதி DL மற்றும் பான் ஆகியவற்றுக்கு முழு DD/MM/YYYY தேவை. பிறப்பு/10-ஆம் சான்றிதழைக் கொண்டு ஆதார் மையத்தில் மாற்றவும்.",
                        "hi": "पासपोर्ट, सारथी DL और पैन के लिए पूरा DD/MM/YYYY अनिवार्य है। जन्म प्रमाण पत्र/10वीं मार्कशीट से आधार सेवा केंद्र पर अपडेट करें।",
                    }.get(
                        lang,
                        "Passport Seva, Sarathi DL, and PAN require full DD/MM/YYYY DOB. Update Aadhaar DOB at an Aadhaar Seva Kendra using Birth Certificate / 10th Marksheet.",
                    ),
                }
            )
        elif norm_d1 != norm_d2:
            issues.append(
                {
                    "severity": "high",
                    "title": {
                        "ta": "பிறந்த தேதி பொருந்தவில்லை",
                        "hi": "जन्मतिथि में अंतर",
                    }.get(lang, "Date of Birth Mismatch"),
                    "detail": {
                        "ta": f"பிறந்த தேதி '{d1s}' மற்றும் '{d2s}' பொருந்தவில்லை.",
                        "hi": f"जन्मतिथि '{d1s}' और '{d2s}' मेल नहीं खाती।",
                    }.get(lang, f"DOB '{d1s}' does not match '{d2s}'."),
                    "fix": {
                        "ta": "விண்ணப்பிக்கும் முன் ஆதார், பான் மற்றும் 10-ஆம்/பிறப்பு சான்றிதழில் பிறந்த தேதியைச் சீரமைக்கவும்.",
                        "hi": "आवेदन से पहले आधार, पैन और 10वीं/जन्म प्रमाण पत्र में जन्मतिथि एक समान करवाएं।",
                    }.get(
                        lang,
                        "Align DOB across Aadhaar, PAN, and 10th/Birth Certificate before applying—mismatches block Aadhaar-PAN linking and Passport verification.",
                    ),
                }
            )

    risk = "low"
    if any(i["severity"] == "high" for i in issues):
        risk = "high"
    elif issues:
        risk = "medium"

    return {"risk": risk, "issues": issues}


PORTAL_UPLOAD_PRESETS: dict[str, dict[str, Any]] = {
    "sarathi_photo": {
        "label": "Sarathi (Driving Licence) — Applicant Photo",
        "max_kb": 20,
        "min_kb": 2,
        "target_size": (140, 180),
        "notes": "Sarathi typically limits applicant photo JPEG to <= 20 KB (white/light background).",
    },
    "sarathi_sign": {
        "label": "Sarathi (Driving Licence) — Signature Scan",
        "max_kb": 20,
        "min_kb": 1,
        "target_size": (200, 80),
        "notes": "Sign with black/blue ink on plain white paper; JPEG <= 20 KB.",
    },
    "pan_photo": {
        "label": "Protean / UTIITSL PAN — Photograph",
        "max_kb": 50,
        "min_kb": 2,
        "target_size": (213, 213),
        "notes": "200 DPI, 3.5cm x 2.5cm / square crop depending on portal, JPEG <= 50 KB.",
    },
    "eci_photo": {
        "label": "Voters' Service Portal (Form 6) — Photo",
        "max_kb": 2000,
        "min_kb": 5,
        "target_size": (300, 380),
        "notes": "Clear front-facing colour photo (JPEG/JPG <= 2 MB).",
    },
}


def check_and_optimize_upload(image_bytes: bytes, preset_id: str) -> dict[str, Any]:
    """Inspect image locally with Pillow and compress/resize to exact Indian portal KB limits."""
    preset = PORTAL_UPLOAD_PRESETS[preset_id]
    orig_kb = round(len(image_bytes) / 1024, 1)

    with Image.open(BytesIO(image_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        orig_dims = img.size
        orig_fmt = img.format or "UNKNOWN"

        rgb = img.convert("RGB")
        target_w, target_h = preset["target_size"]
        fitted = ImageOps.contain(rgb, (target_w * 2, target_h * 2), Image.Resampling.LANCZOS)

        # Iteratively compress locally until <= max_kb
        best_bytes = b""
        for scale in (1.0, 0.75, 0.55):
            w = max(80, int(target_w * scale))
            h = max(40, int(target_h * scale))
            resized = ImageOps.contain(fitted, (w, h), Image.Resampling.LANCZOS)
            for quality in (88, 78, 68, 58, 48, 38):
                buf = BytesIO()
                resized.save(buf, format="JPEG", quality=quality, optimize=True)
                data = buf.getvalue()
                best_bytes = data
                if len(data) <= preset["max_kb"] * 1024:
                    out_kb = round(len(data) / 1024, 1)
                    return {
                        "orig_kb": orig_kb,
                        "orig_dims": orig_dims,
                        "orig_format": orig_fmt,
                        "passes_original": orig_fmt.upper() in ("JPEG", "JPG") and orig_kb <= preset["max_kb"],
                        "optimized_bytes": data,
                        "optimized_kb": out_kb,
                        "optimized_dims": resized.size,
                        "max_kb": preset["max_kb"],
                        "notes": preset["notes"],
                    }

        out_kb = round(len(best_bytes) / 1024, 1)
        return {
            "orig_kb": orig_kb,
            "orig_dims": orig_dims,
            "orig_format": orig_fmt,
            "passes_original": False,
            "optimized_bytes": best_bytes,
            "optimized_kb": out_kb,
            "optimized_dims": fitted.size,
            "max_kb": preset["max_kb"],
            "notes": preset["notes"],
        }


# ---------------- 4. STUCK / REJECTION RESCUE PLAYBOOKS ----------------

RESCUE_PLAYBOOKS: dict[str, dict[str, Any]] = {
    "passport_pv_adverse": {
        "title": "Passport: Adverse / Pending Police Verification",
        "cause": "Applicant was unavailable during police visit, stayed <1 year without declaring prior address, or address proof differed from present address.",
        "steps": [
            "Log in to passportindia.gov.in -> Check exact Police Verification remark under 'Track Application Status'.",
            "Book an appointment at the Regional Passport Office (RPO) Enquiry Counter (do NOT submit a duplicate fresh application!).",
            "Carry original present-address proofs + previous 1-year address proofs + neighbour/landlord confirmation if rented.",
            "Submit written clarification at RPO to trigger Re-Police Verification or pay penalty if personal details were omitted.",
        ],
        "portal": "https://www.passportindia.gov.in",
        "escalation": "CPGRAMS (pgportal.gov.in -> Ministry of External Affairs) if pending >30 days after police visit.",
    },
    "dl_ll_expired": {
        "title": "Driving Licence: Learner's Licence Expired (After 180 Days)",
        "cause": "Permanent DL test was not cleared within the 6-month (180-day) LL validity window.",
        "steps": [
            "An expired LL cannot be renewed—you must apply for a Fresh Learner's Licence on sarathi.parivahan.gov.in.",
            "Use 'Application for New Learner Licence' -> tick 'Hold Expired LL' if prompted in your state.",
            "Pay the LL fee again (~₹150–₹200) and complete the LL test.",
            "Note: You can book the Permanent DL test once the fresh LL is active (check state RTO rule on whether the 30-day wait applies again).",
        ],
        "portal": "https://sarathi.parivahan.gov.in",
        "escalation": "State Transport Commissioner / Parivahan Grievance Helpdesk.",
    },
    "pan_aadhaar_mismatch": {
        "title": "PAN–Aadhaar Linking Failed (Name / DOB / Gender Mismatch)",
        "cause": "Inoperative PAN or linking error because Name, DOB, or Gender differs between PAN database and UIDAI Aadhaar.",
        "steps": [
            "Compare exact spelling and DD/MM/YYYY DOB on e-Aadhaar PDF vs PAN card.",
            "If Aadhaar is wrong: update Aadhaar via myaadhaar.uidai.gov.in (or Aadhaar Seva Kendra for DOB/Name).",
            "If PAN is wrong: submit PAN Correction on Protean (NSDL) or UTIITSL using Aadhaar e-KYC.",
            "Wait 7–10 days for database sync, then retry 'Link Aadhaar' on incometax.gov.in.",
        ],
        "portal": "https://www.incometax.gov.in",
        "escalation": "Protean / Income Tax e-Nivaran grievance portal.",
    },
    "aadhaar_no_mobile": {
        "title": "Aadhaar: Mobile Number Not Linked / Rejections",
        "cause": "Online e-KYC services (faceless DL, Instant e-PAN, online Aadhaar address update) fail because no active mobile number is linked.",
        "steps": [
            "Mobile number linking/change CANNOT be done online—visit an authorized Aadhaar Seva Kendra, Bank, or Post Office centre.",
            "Book a slot at appointments.uidai.gov.in -> select 'Aadhaar Update' -> 'Mobile Number'.",
            "No documents are needed solely for mobile linking—only your biometric verification and ₹75 fee.",
            "Updates usually activate within 48–72 hours (track with URN).",
        ],
        "portal": "https://appointments.uidai.gov.in",
        "escalation": "UIDAI Toll-Free 1947 or myaadhaar.uidai.gov.in Grievance.",
    },
    "state_cert_delay": {
        "title": "State Certificate Delayed / Hold at Revenue Office",
        "cause": "Missing Tehsildar/VAO/Lekhpal field verification, blurry scan, or missing self-declaration/lineage proof.",
        "steps": [
            "Check exact Officer Remark on your State e-District portal using your Application Reference Number.",
            "If marked 'Query / Send Back', upload the exact missing scan (e.g., Ration Card or Self-Declaration) from your citizen login instead of paying for a new application.",
            "Visit the local VAO / Talathi / Lekhpal with the printed Application Slip and original proofs for field sign-off.",
            "If past your State's Right to Public Services (RTPS) SLA (typically 15–21 days), file an online First Appeal / State CM Helpline grievance.",
        ],
        "portal": "https://serviceonline.gov.in",
        "escalation": "State RTPS Appellate Authority / pgportal.gov.in.",
    },
}


# ---------------- 5. PRINTABLE BILINGUAL PRE-FILL & CSC PACK ----------------

def build_printable_pack_html(
    service: dict[str, Any],
    subtype: dict[str, Any],
    docs: list[dict[str, Any]],
    checked_map: dict[str, bool],
    state: str | None,
    age: int | None,
    ui: dict[str, Any],
) -> str:
    """Generate a self-contained printable HTML checklist & bilingual CSC pre-fill pack."""
    overlay = get_state_overlay(state)
    svc_id = service["id"]
    sub_id = subtype["id"]

    rows_html: list[str] = []
    for doc in docs:
        doc_key = f"{svc_id}:{sub_id}:{doc['id']}"
        is_checked = checked_map.get(doc_key, False)
        status_txt = "READY" if is_checked else ("NOT NEEDED (AGE)" if not doc.get("applicable_for_user", True) else "NEEDED")
        opts = ", ".join(html.escape(o) for o in doc.get("accepted_options", []))
        note = html.escape(doc.get("notes", ""))
        rows_html.append(
            f"<tr>"
            f"<td><strong>{status_txt}</strong></td>"
            f"<td><strong>{html.escape(doc['name'])}</strong></td>"
            f"<td>{opts}{f'<br/><em>Note: {note}</em>' if note else ''}</td>"
            f"</tr>"
        )

    steps_html = "".join(f"<li>{html.escape(s)}</li>" for s in subtype.get("steps", []))

    overlay_html = ""
    if overlay:
        overlay_html = (
            f"<div class='box'>"
            f"<h3>State Guide: {html.escape(state or '')} ({html.escape(overlay['edistrict_name'])})</h3>"
            f"<p><strong>Verifying Officers:</strong> {html.escape(overlay['verifying_chain'])}<br/>"
            f"<strong>Portal:</strong> {html.escape(overlay['edistrict_url'])}<br/>"
            f"<strong>State Rule Note:</strong> {html.escape(overlay['domicile_rule'])}</p>"
            f"</div>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>{html.escape(service['name'])} — Vazhikatti Pre-Fill Pack</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 860px; margin: 24px auto; color: #0f172a; line-height: 1.45; }}
  h1 {{ margin-bottom: 4px; font-size: 1.4rem; }}
  .muted {{ color: #475569; margin-top: 0; }}
  .box {{ border: 1px solid #cbd5e1; border-radius: 8px; padding: 12px 16px; margin: 14px 0; background: #f8fafc; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; vertical-align: top; font-size: 0.92rem; }}
  th {{ background: #e2e8f0; }}
  @media print {{ body {{ margin: 10px; }} }}
</style>
</head>
<body>
  <h1>{html.escape(service['name'])} — {html.escape(subtype['name'])}</h1>
  <p class="muted">{html.escape(str(ui.get('official_portal', 'Official Portal')))}: {html.escape(service['official_url'])} |
     State/UT: {html.escape(state or 'Not specified')} | Age: {html.escape(str(age) if age is not None else 'Not specified')}</p>
  <div class="box">
    <strong>{html.escape(str(ui.get('eligibility', 'Eligibility')))}:</strong> {html.escape(subtype.get('eligibility', 'See portal'))}<br/>
    <strong>{html.escape(str(ui.get('fees', 'Fees')))}:</strong> {html.escape(subtype.get('fees', 'See portal'))}
  </div>
  {overlay_html}
  <h3>{html.escape(str(ui.get('checklist_header', 'Document Checklist')))}</h3>
  <table>
    <thead><tr><th>Status</th><th>Requirement</th><th>Accepted Options & Notes</th></tr></thead>
    <tbody>{''.join(rows_html)}</tbody>
  </table>
  <h3>{html.escape(str(ui.get('steps', 'Application Steps')))}</h3>
  <ol>{steps_html}</ol>
  <p class="muted"><small>Generated locally by Vazhikatti AI. Always carry originals + 2 self-attested photocopies when visiting RTO / PSK / CSC.</small></p>
</body>
</html>"""



# ---------------- 6. LIFE-EVENT & FAMILY DOCUMENT ORCHESTRATOR ----------------

HOUSEHOLD_ASSETS: dict[str, str] = {
    "aadhaar_mobile": "Your Aadhaar has an active linked mobile (OTP)",
    "parent_spouse_aadhaar": "Parent's or Spouse's Aadhaar (with active OTP)",
    "tenth_cert": "Class 10th / SSC Marksheet",
    "birth_cert": "Birth Certificate (Municipal / CRS)",
    "marriage_cert": "Registered Marriage Certificate",
    "parents_passports": "Both Parents' Valid Passports",
    "parent_ration_card": "Existing Family / Parents' Ration Card",
    "learners_licence": "Learner's Licence held for 30+ days",
}

LIFE_EVENTS: dict[str, dict[str, Any]] = {
    "turned_18": {
        "title": "Just Turned 18 (Adult Citizen Starter Pack)",
        "summary": "Unlocks PAN, Voter ID, Driving Licence, and Adult Passport in the shortest legal sequence without redundant visits.",
        "milestones": [
            {
                "day": "Day 1",
                "owner": "You (with Parent if needed)",
                "title": "Verify Aadhaar Mobile OTP & Full DD/MM/YYYY DOB",
                "portal": "appointments.uidai.gov.in",
                "fee_inr": 75,
                "done_if": ("aadhaar_mobile",),
                "requires": (),
                "note": "Required once at an Aadhaar Kendra if mobile isn't linked; unlocks paperless e-KYC everywhere else.",
            },
            {
                "day": "Day 2",
                "owner": "You",
                "title": "Get Free Instant e-PAN (Aadhaar OTP)",
                "portal": "incometax.gov.in",
                "fee_inr": 0,
                "done_if": (),
                "requires": ("aadhaar_mobile",),
                "note": "Issued in ~10 minutes for ₹0 (skip ₹107 physical fee unless you want the plastic card).",
            },
            {
                "day": "Day 2",
                "owner": "You",
                "title": "Register as New Voter (Form 6)",
                "portal": "voters.eci.gov.in",
                "fee_inr": 0,
                "done_if": (),
                "requires": (),
                "note": "Use 10th Marksheet / Birth Cert for DOB + Aadhaar/Utility Bill for residence.",
            },
            {
                "day": "Day 3",
                "owner": "You",
                "title": "Apply for Faceless Learner's Licence (LL)",
                "portal": "sarathi.parivahan.gov.in",
                "fee_inr": 200,
                "done_if": ("learners_licence",),
                "requires": ("aadhaar_mobile",),
                "note": "Take the online LL test from home; valid for 180 days.",
            },
            {
                "day": "Day 33+",
                "owner": "You",
                "title": "Upgrade to Permanent Driving Licence (after 30-day statutory wait)",
                "portal": "sarathi.parivahan.gov.in",
                "fee_inr": 700,
                "done_if": (),
                "requires": ("learners_licence",),
                "note": "Mandatory 30-day waiting window after LL issue; do not let LL expire at Day 180.",
            },
            {
                "day": "Day 35",
                "owner": "You",
                "title": "Apply for Fresh Adult Passport (Non-ECR via 10th Pass)",
                "portal": "passportindia.gov.in",
                "fee_inr": 2500,
                "done_if": (),
                "requires": ("tenth_cert",),
                "note": "Bring 10th Marksheet + Aadhaar + Instant e-PAN for smooth PSK verification.",
            },
        ],
    },
    "moved_city": {
        "title": "Moved to a New City (Rented / No Own Bills)",
        "summary": "Solves the 'no utility bill in my name' trap using Head-of-Family (HoF) Aadhaar + downstream updates.",
        "milestones": [
            {
                "day": "Day 1",
                "owner": "Parent / Spouse + You",
                "title": "Update Aadhaar Address via HoF Consent (or Rent Agreement)",
                "portal": "myaadhaar.uidai.gov.in",
                "fee_inr": 75,
                "done_if": (),
                "requires": ("parent_spouse_aadhaar",),
                "note": "Parent/Spouse approves address sharing via OTP; no electricity bill in your name needed.",
            },
            {
                "day": "Day 8",
                "owner": "You",
                "title": "Transfer / Shift Voter Constituency (Form 8)",
                "portal": "voters.eci.gov.in",
                "fee_inr": 0,
                "done_if": (),
                "requires": (),
                "note": "Creates an additional local residence proof in your new city.",
            },
            {
                "day": "Day 10",
                "owner": "You",
                "title": "Apply for Faceless LL / DL Address Change",
                "portal": "sarathi.parivahan.gov.in",
                "fee_inr": 200,
                "done_if": (),
                "requires": ("aadhaar_mobile",),
                "note": "Uses updated Aadhaar e-KYC automatically.",
            },
            {
                "day": "Day 12",
                "owner": "You",
                "title": "Passport Re-issue / Fresh (Declare <1 Year Prior Addresses)",
                "portal": "passportindia.gov.in",
                "fee_inr": 2500,
                "done_if": (),
                "requires": (),
                "note": "CRITICAL: If living at new address <1 year, list all prior addresses from the past 12 months to avoid adverse Police Verification.",
            },
        ],
    },
    "newborn_child": {
        "title": "Newborn Baby & Minor Identity Pack",
        "summary": "Sequences Birth Certificate, Baal Aadhaar, Ration Card member addition, and Minor Passport across both parents.",
        "milestones": [
            {
                "day": "Day 1–21",
                "owner": "Hospital / Parents",
                "title": "Obtain Municipal Birth Certificate (CRS Portal)",
                "portal": "dc.crsorgi.gov.in",
                "fee_inr": 0,
                "done_if": ("birth_cert",),
                "requires": (),
                "note": "Free within 21 days of birth; mandatory root document for Baal Aadhaar & Minor Passport.",
            },
            {
                "day": "Day 22",
                "owner": "Either Parent + Baby",
                "title": "Enroll for Baal Aadhaar (Blue Aadhaar, Age < 5)",
                "portal": "appointments.uidai.gov.in",
                "fee_inr": 0,
                "done_if": (),
                "requires": ("birth_cert", "parent_spouse_aadhaar"),
                "note": "No child biometrics until age 5; linked to one parent's Aadhaar biometrics.",
            },
            {
                "day": "Day 25",
                "owner": "Head of Family",
                "title": "Add Child to Family Ration Card (NFSA)",
                "portal": "nfsa.gov.in / State e-District",
                "fee_inr": 30,
                "done_if": (),
                "requires": ("birth_cert", "parent_ration_card"),
                "note": "Carry Birth Certificate + Baal Aadhaar + Head of Family Aadhaar.",
            },
            {
                "day": "Day 30",
                "owner": "Both Parents + Child",
                "title": "Apply for Minor Passport (Annexure D)",
                "portal": "passportindia.gov.in",
                "fee_inr": 1750,
                "done_if": (),
                "requires": ("birth_cert", "parents_passports"),
                "note": "Police verification is typically exempted if at least one parent holds a valid passport with clean PV.",
            },
        ],
    },
    "marriage_update": {
        "title": "Post-Marriage Name / Address / Family Update",
        "summary": "Prevents Ration Card blocking and Aadhaar-PAN mismatch after marriage.",
        "milestones": [
            {
                "day": "Day 1",
                "owner": "Both Spouses",
                "title": "Obtain Registered Marriage Certificate",
                "portal": "serviceonline.gov.in / State e-District",
                "fee_inr": 100,
                "done_if": ("marriage_cert",),
                "requires": (),
                "note": "Foundation proof for surname change, HoF Aadhaar, and spouse endorsement on Passport.",
            },
            {
                "day": "Day 7",
                "owner": "Spouse + You",
                "title": "Update Aadhaar Address / Name (via HoF or Marriage Cert)",
                "portal": "myaadhaar.uidai.gov.in",
                "fee_inr": 75,
                "done_if": (),
                "requires": ("marriage_cert", "parent_spouse_aadhaar"),
                "note": "Update Aadhaar FIRST before PAN so Aadhaar-PAN link stays intact.",
            },
            {
                "day": "Day 15",
                "owner": "You",
                "title": "Sync PAN Name (only if surname changed on Aadhaar)",
                "portal": "onlineservices.nsdl.com",
                "fee_inr": 107,
                "done_if": (),
                "requires": ("marriage_cert",),
                "note": "Skip if you did not change your name.",
            },
            {
                "day": "Day 20",
                "owner": "Parents + You",
                "title": "Get Deletion Certificate from Parents' Ration Card -> Join Spouse's Card",
                "portal": "nfsa.gov.in / State Food Portal",
                "fee_inr": 30,
                "done_if": (),
                "requires": ("parent_ration_card",),
                "note": "CRITICAL: NFSA rejects new ration card addition if your Aadhaar is still active on parents' card.",
            },
            {
                "day": "Day 25",
                "owner": "You",
                "title": "Re-issue Passport with Spouse Name / New Address",
                "portal": "passportindia.gov.in",
                "fee_inr": 2500,
                "done_if": (),
                "requires": ("marriage_cert",),
                "note": "Carry Marriage Certificate + Spouse Passport copy if available.",
            },
        ],
    },
    "senior_60_plus": {
        "title": "Senior Citizen (60+) Renewals & Exemptions Pack",
        "summary": "Highlights age-based medical form rules (40+/60+) and Passport Non-ECR exemptions (50+).",
        "milestones": [
            {
                "day": "Day 1",
                "owner": "Applicant + MBBS Doctor",
                "title": "Get Form 1A Medical Certificate (Mandatory for DL Renewal 40+/60+)",
                "portal": "sarathi.parivahan.gov.in",
                "fee_inr": 400,
                "done_if": (),
                "requires": (),
                "note": "CRITICAL: Form 1A signed by an MBBS doctor is strictly mandatory once age is 40+.",
            },
            {
                "day": "Day 3",
                "owner": "Applicant",
                "title": "Passport Re-issue (Automatic Non-ECR at Age 50+)",
                "portal": "passportindia.gov.in",
                "fee_inr": 2500,
                "done_if": (),
                "requires": (),
                "note": "Citizens aged 50+ automatically qualify for Non-ECR even without a Class 10th certificate.",
            },
            {
                "day": "Day 5",
                "owner": "Applicant",
                "title": "Aadhaar Mobile/Biometric Sync + Senior/Ayushman Benefits",
                "portal": "appointments.uidai.gov.in",
                "fee_inr": 75,
                "done_if": ("aadhaar_mobile",),
                "requires": (),
                "note": "Enables doorstep digital life certificate (Jeevan Pramaan) and senior healthcare e-KYC.",
            },
        ],
    },
}


def build_life_event_roadmap(
    event_id: str,
    owned_assets: set[str],
    state: str | None = None,
    lang: str = "en",
) -> dict[str, Any]:
    """Compute a multi-person, dependency-aware timeline and ₹ budget for an Indian life event."""
    event = LIFE_EVENTS[event_id]
    roadmap_steps: list[dict[str, Any]] = []
    total_fee = 0
    ready_now = 0
    loc_milestones = LOCALIZED_LIFE_EVENT_MILESTONES.get(lang, {}).get(event_id, [])

    for idx, item in enumerate(event["milestones"]):
        done_if = item["done_if"]
        requires = item["requires"]
        is_done = bool(done_if) and any(asset in owned_assets for asset in done_if)
        missing_reqs = [
            get_localized_label(LOCALIZED_HOUSEHOLD_ASSETS, lang, req, HOUSEHOLD_ASSETS.get(req, req))
            for req in requires
            if req not in owned_assets
        ]

        if is_done:
            status = "done"
            fee = 0
        elif not missing_reqs:
            status = "ready"
            fee = int(item["fee_inr"])
            ready_now += 1
        else:
            status = "waiting"
            fee = int(item["fee_inr"])

        loc_item = loc_milestones[idx] if idx < len(loc_milestones) else {}
        total_fee += fee
        roadmap_steps.append(
            {
                "day": loc_item.get("day", item["day"]),
                "owner": loc_item.get("owner", item["owner"]),
                "title": loc_item.get("title", item["title"]),
                "portal": item["portal"],
                "fee_inr": fee,
                "status": status,
                "missing_reqs": missing_reqs,
                "note": loc_item.get("note", item["note"]),
            }
        )

    return {
        "event_title": get_localized_label(LOCALIZED_LIFE_EVENT_TITLES, lang, event_id, event["title"]),
        "summary": get_localized_label(LOCALIZED_LIFE_EVENT_SUMMARIES, lang, event_id, event["summary"]),
        "steps": roadmap_steps,
        "total_fee_inr": total_fee,
        "ready_now": ready_now,
        "state_overlay": get_state_overlay(state, lang=lang),
    }


# ---------------- 7. SARKARI SCAM & FAKE-PORTAL SHIELD ----------------

AUTHORIZED_PRIVATE_PAN_HOSTS = {
    "onlineservices.nsdl.com",
    "tin.tin.nsdl.com",
    "www.tin-nsdl.com",
    "www.protean-tinpan.com",
    "protean-tinpan.com",
    "www.pan.utiitsl.com",
    "pan.utiitsl.com",
}

OFFICIAL_SERVICE_INFO: dict[str, dict[str, Any]] = {
    "driving_license": {"name": "Driving Licence (Sarathi)", "url": "https://sarathi.parivahan.gov.in", "max_official_fee": 1000},
    "passport": {"name": "Indian Passport (PSK)", "url": "https://www.passportindia.gov.in", "max_official_fee": 6000},
    "pan_card": {"name": "PAN Card / Instant e-PAN", "url": "https://www.incometax.gov.in", "max_official_fee": 110},
    "voter_id": {"name": "Voter ID (Form 6 / Form 8)", "url": "https://voters.eci.gov.in", "max_official_fee": 0},
    "aadhaar": {"name": "Aadhaar (UIDAI)", "url": "https://myaadhaar.uidai.gov.in", "max_official_fee": 125},
    "state_certificates": {"name": "State e-District Certificates", "url": "https://serviceonline.gov.in", "max_official_fee": 100},
    "ration_card": {"name": "Ration Card (NFSA)", "url": "https://nfsa.gov.in", "max_official_fee": 50},
    "birth_marriage_cert": {"name": "Birth & Marriage Certificate (CRS)", "url": "https://dc.crsorgi.gov.in", "max_official_fee": 500},
    "epfo_uan": {"name": "EPFO / PF & UAN KYC", "url": "https://unifiedportal-mem.epfindia.gov.in", "max_official_fee": 0},
    "pm_kisan": {"name": "PM-KISAN Samman Nidhi", "url": "https://pmkisan.gov.in", "max_official_fee": 0},
    "scholarship_nsp": {"name": "National Scholarship Portal (NSP)", "url": "https://scholarships.gov.in", "max_official_fee": 0},
}

GOV_BRAND_KEYWORDS = (
    "parivahan",
    "sarathi",
    "passport",
    "aadhaar",
    "aadhar",
    "uidai",
    "incometax",
    "pancard",
    "pan-card",
    "voter",
    "nvsp",
    "eci",
    "ayushman",
    "pmjay",
    "pmkisan",
    "pm-kisan",
    "eshram",
    "ration",
    "edistrict",
    "echallan",
    "epfo",
    "digilocker",
)

SCAM_SMS_TRIGGERS = (
    ".apk",
    "kyc suspended",
    "kyc expired",
    "account blocked",
    "challan pending",
    "pay immediately",
    "urgent update",
    "free laptop",
    "free scooty",
    "processing charge",
)


def verify_portal_or_message(
    raw_text: str,
    service_id: str | None = None,
    quoted_fee_inr: int | None = None,
    lang: str = "en",
) -> dict[str, Any]:
    """Inspect a pasted URL, SMS, WhatsApp forward, or agent fee quote for phishing/overcharge risk."""
    text = raw_text.strip()
    findings: list[str] = []
    risk = "safe"

    # Extract URLs or bare domains
    url_matches = re.findall(r"(?:https?://)?(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}(?:/[^\s]*)?", text)
    domains: list[str] = []
    for raw_u in url_matches:
        candidate = raw_u if raw_u.startswith(("http://", "https://")) else f"https://{raw_u}"
        host = (urlparse(candidate).hostname or "").lower()
        if host and host not in domains:
            domains.append(host)

    official_hits: list[str] = []
    suspicious_hits: list[str] = []

    for host in domains:
        is_gov = host.endswith((".gov.in", ".nic.in")) or host in AUTHORIZED_PRIVATE_PAN_HOSTS
        if is_gov:
            official_hits.append(host)
        else:
            suspicious_hits.append(host)
            looks_like_gov = any(kw in host for kw in GOV_BRAND_KEYWORDS)
            if looks_like_gov or host.endswith((".xyz", ".site", ".top", ".info", ".click")):
                risk = "scam"
                findings.append(
                    {
                        "ta": f"போலி / ஃபிஷிங் இணையதளம்: `{host}` அதிகாரப்பூர்வ `.gov.in` / `.nic.in` அரசு தளம் அல்ல.",
                        "hi": f"फ़िशिंग / नकली डोमेन: `{host}` आधिकारिक `.gov.in` / `.nic.in` सरकारी पोर्टल नहीं है।",
                    }.get(
                        lang,
                        f"Phishing / Lookalike domain detected: `{host}` is NOT an official `.gov.in` / `.nic.in` government portal.",
                    )
                )
            else:
                if risk == "safe":
                    risk = "caution"
                findings.append(
                    {
                        "ta": f"அதிகாரப்பூர்வமற்ற தளம் `{host}`: தனியார் / மூன்றாம் தரப்பு தளங்கள் இந்திய அரசு தளங்கள் அல்ல.",
                        "hi": f"अनौपचारिक डोमेन `{host}`: निजी/तृतीय-पक्ष वेबसाइटें आधिकारिक सरकारी पोर्टल नहीं हैं।",
                    }.get(
                        lang,
                        f"Unofficial domain `{host}`: private/third-party sites are not official Indian government portals.",
                    )
                )

    lower_text = text.lower()
    if any(trig in lower_text for trig in SCAM_SMS_TRIGGERS):
        risk = "scam"
        findings.append(
            {
                "ta": "செய்தியில் வழக்கமான சைபர் மோசடி வார்த்தைகள் (`.apk` கோப்பு, KYC முடக்கம், அவசர சலான்) உள்ளன.",
                "hi": "संदेश में सामान्य साइबर ठगी के संकेत (`.apk` फ़ाइल, KYC बंद, तुरंत चालान भुगतान) हैं।",
            }.get(
                lang,
                "Message uses common cyber-scam urgency/APK triggers (e.g., `.apk` file, blocked KYC, or urgent challan payment).",
            )
        )

    # Extract fee from text if user didn't enter one explicitly
    detected_fee = quoted_fee_inr
    if detected_fee is None:
        m_fee = re.search(r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]{0,6})", text, flags=re.IGNORECASE)
        if m_fee:
            detected_fee = int(m_fee.group(1).replace(",", ""))

    recommended = OFFICIAL_SERVICE_INFO.get(service_id or "")
    if recommended and detected_fee is not None and detected_fee > 0:
        max_official = int(recommended["max_official_fee"])
        if detected_fee > max_official:
            if risk == "safe":
                risk = "overcharge"
            findings.append(
                {
                    "ta": f"அதிக கட்டண எச்சரிக்கை: {recommended['name']} சேவைக்கு ₹{detected_fee} கேட்கப்படுகிறது; அதிகாரப்பூர்வ கட்டணம் ₹0–₹{max_official} மட்டுமே.",
                    "hi": f"अधिक शुल्क चेतावनी: {recommended['name']} के लिए ₹{detected_fee} मांगे गए हैं, जबकि आधिकारिक शुल्क ₹0–₹{max_official} है।",
                }.get(
                    lang,
                    f"Fee Overcharge Alert: ₹{detected_fee} quoted for {recommended['name']}, whereas official government portal fee is ₹0–₹{max_official}.",
                )
            )

    if not domains and not findings:
        if official_hits:
            risk = "safe"
        elif detected_fee is not None and recommended:
            findings.append(
                {
                    "ta": f"குறிப்பிட்ட ₹{detected_fee} அரசு கட்டண வரம்புக்குள் (அதிகபட்சம் ₹{recommended['max_official_fee']}) உள்ளது.",
                    "hi": f"बताया गया शुल्क ₹{detected_fee} आधिकारिक सीमा (अधिकतम ₹{recommended['max_official_fee']}) के भीतर है।",
                }.get(
                    lang,
                    f"Quoted ₹{detected_fee} is within official fee limits (up to ₹{recommended['max_official_fee']}).",
                )
            )
        else:
            risk = "caution"
            findings.append(
                {
                    "ta": "URL அல்லது கட்டணத் தொகை இல்லை—சரிபார்க்க இணைப்பு, SMS அல்லது ₹ தொகையை ஒட்டவும்.",
                    "hi": "कोई URL या शुल्क राशि नहीं मिली—जांचने के लिए लिंक, SMS या ₹ राशि पेस्ट करें।",
                }.get(
                    lang,
                    "No URL or fee amount found—paste a link, SMS, or ₹ amount to verify.",
                )
            )

    if official_hits and not suspicious_hits and risk == "safe":
        findings.append(
            {
                "ta": f"சரிபார்க்கப்பட்ட அதிகாரப்பூர்வ அரசு / அங்கீகரிக்கப்பட்ட தளம்: `{', '.join(official_hits)}`.",
                "hi": f"सत्यापित आधिकारिक सरकारी / अधिकृत डोमेन: `{', '.join(official_hits)}`।",
            }.get(
                lang,
                f"Verified official government/authorized domain: `{', '.join(official_hits)}`.",
            )
        )

    return {
        "risk": risk,  # safe | overcharge | caution | scam
        "domains": domains,
        "official_hits": official_hits,
        "suspicious_hits": suspicious_hits,
        "findings": findings,
        "recommended_portal": recommended,
    }


# ---------------- 8. VOICE-TO-CHECKLIST & REGIONAL AUDIO HELPERS ----------------

BCP47_BY_LANG: dict[str, str] = {
    "ta": "ta-IN",
    "hi": "hi-IN",
    "te": "te-IN",
    "kn": "kn-IN",
    "ml": "ml-IN",
    "bn": "bn-IN",
    "mr": "mr-IN",
    "gu": "gu-IN",
    "en": "en-IN",
    "auto": "en-IN",
}

DOC_VOICE_SYNONYMS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("aadhaar", "aadhar", "ஆதார்", "आधार", "ఆధార్", "ಆಧಾರ್", "ആധാർ", "আধার", "આધાર"), ("aadhaar", "aadhar")),
    (("pan", "பான்", "पैन", "पॅन", "పాన్", "ಪ್ಯಾನ್", "പാൻ", "প্যান", "પાન"), ("pan",)),
    (("passport", "பாஸ்போர்ட்", "पासपोर्ट", "పాస్", "ಪಾಸ್", "പാസ്", "পাসপোর্ট", "પાસપોર્ટ"), ("passport",)),
    (("birth", "பிறப்பு", "जन्म", "జనన", "ಜನನ", "ജനന", "জন্ম", "जन्म", "જન્મ"), ("birth",)),
    (("10th", "tenth", "ssc", "matric", "marksheet", "பத்தாம்", "दसवीं", "मार्कशीट"), ("10th", "matric", "marksheet")),
    (("voter", "epic", "வாக்காளர்", "वोटर", "ओळखपत्र", "ఓటర్", "ಮತದಾರ", "വോട്ടർ", "ভোটার", "મતદાર"), ("voter", "epic")),
    (("electricity", "bill", "utility", "water", "gas", "மின்சார", "बिजली", "बिल", "బిల్"), ("electricity", "utility", "water", "gas", "bill")),
    (("rent", "lease", "வாடகை", "किराया"), ("rent", "lease")),
    (("bank", "passbook", "வங்கி", "बैंक", "पासबुक"), ("bank", "passbook")),
    (("ration", "ரேஷன்", "राशन", "రేషన్", "ಪಡಿತರ", "റേഷൻ", "রেশন", "રેશન"), ("ration",)),
    (("photo", "photograph", "signature", "புகைப்படம்", "फोटो"), ("photo", "photograph", "signature")),
    (("form 1a", "medical", "1a"), ("form 1a", "medical")),
    (("form 1", "fitness"), ("form 1",)),
    (("learner", "ll"), ("learner", "ll")),
    (("income", "salary", "வருமான", "आय"), ("income", "salary")),
    (("caste", "சாதி", "जाति"), ("caste",)),
    (("marriage", "திருமண", "शादी", "विवाह"), ("marriage",)),
)

NEGATIVE_VOICE_TOKENS = (
    "don't have",
    "dont have",
    "do not have",
    "no ",
    "missing",
    "without",
    "not having",
    "இல்லை",
    "नहीं",
    "नही",
    "లేదు",
    "ಇಲ್ಲ",
    "ഇല്ല",
    "নেই",
    "नाही",
    "નથી",
)


def apply_voice_command_to_checklist(
    transcript: str,
    docs: list[dict[str, Any]],
    service_id: str,
    subtype_id: str,
    checked_map: dict[str, bool],
) -> dict[str, Any]:
    """Match spoken/dictated doc mentions in English/Indic languages and tick/untick checklist items."""
    text = transcript.strip().lower()
    if not text:
        return {"updated": [], "missing": [d["name"] for d in docs]}

    is_negative = any(neg in text for neg in NEGATIVE_VOICE_TOKENS)
    updated: list[str] = []

    for doc in docs:
        clean_opts = " ".join(re.sub(r"\([^)]*\)", "", opt) for opt in doc.get("accepted_options", []))
        doc_blob = (doc["name"] + " " + clean_opts).lower()
        doc_key = f"{service_id}:{subtype_id}:{doc['id']}"
        matched = False
        for spoken_kws, doc_kws in DOC_VOICE_SYNONYMS:
            if any(sk in text for sk in spoken_kws) and any(dk in doc_blob for dk in doc_kws):
                matched = True
                break
        if matched:
            checked_map[doc_key] = not is_negative
            updated.append(doc["name"])

    missing = [
        d["name"]
        for d in docs
        if d.get("applicable_for_user", True) and not checked_map.get(f"{service_id}:{subtype_id}:{d['id']}", False)
    ]
    return {"updated": updated, "missing": missing, "action": "unticked" if is_negative else "ticked"}



# ---------------- 9. LOCALIZED TOOLKIT CONTENT (TAMIL & HINDI + FALLBACK) ----------------

LOCALIZED_LIFE_EVENT_TITLES: dict[str, dict[str, str]] = {
    "ta": {
        "turned_18": "18 வயது பூர்த்தி (புதிய குடிமகன் தொகுப்பு)",
        "moved_city": "புதிய நகரத்திற்கு இடம்பெயர்வு (வாடகை வீடு)",
        "newborn_child": "பிறந்த குழந்தை & சிறார் ஆவணங்கள்",
        "marriage_update": "திருமணத்திற்குப் பின் பெயர் / முகவரி மாற்றம்",
        "senior_60_plus": "மூத்த குடிமக்கள் (60+) புதுப்பிப்பு & சலுகைகள்",
    },
    "hi": {
        "turned_18": "18 वर्ष पूर्ण (वयस्क नागरिक स्टार्टर पैक)",
        "moved_city": "नए शहर में स्थानांतरण (किराए का घर)",
        "newborn_child": "नवजात शिशु और नाबालिग पहचान पैक",
        "marriage_update": "विवाह के बाद नाम / पता / परिवार अपडेट",
        "senior_60_plus": "वरिष्ठ नागरिक (60+) नवीनीकरण और छूट",
    },
}

LOCALIZED_HOUSEHOLD_ASSETS: dict[str, dict[str, str]] = {
    "ta": {
        "aadhaar_mobile": "உங்கள் ஆதாரில் செயலில் உள்ள மொபைல் (OTP) இணைக்கப்பட்டுள்ளது",
        "parent_spouse_aadhaar": "பெற்றோர் / வாழ்க்கைத் துணை ஆதார் (OTP உடன்)",
        "tenth_cert": "10-ஆம் வகுப்பு மதிப்பெண் சான்றிதழ்",
        "birth_cert": "பிறப்பு சான்றிதழ் (நகராட்சி / CRS)",
        "marriage_cert": "பதிவு செய்யப்பட்ட திருமண சான்றிதழ்",
        "parents_passports": "பெற்றோர் இருவரின் செல்லுபடியாகும் பாஸ்போர்ட்",
        "parent_ration_card": "குடும்ப / பெற்றோரின் ரேஷன் கார்டு",
        "learners_licence": "30+ நாட்களாக உள்ள பழகுநர் உரிமம் (LL)",
    },
    "hi": {
        "aadhaar_mobile": "आपके आधार से सक्रिय मोबाइल नंबर (OTP) जुड़ा है",
        "parent_spouse_aadhaar": "माता-पिता / जीवनसाथी का आधार (OTP सहित)",
        "tenth_cert": "कक्षा 10वीं / SSC मार्कशीट",
        "birth_cert": "जन्म प्रमाण पत्र (नगर निगम / CRS)",
        "marriage_cert": "पंजीकृत विवाह प्रमाण पत्र",
        "parents_passports": "माता-पिता दोनों के वैध पासपोर्ट",
        "parent_ration_card": "परिवार / माता-पिता का राशन कार्ड",
        "learners_licence": "30+ दिन पुराना वैध लर्निंग लाइसेंस (LL)",
    },
}

LOCALIZED_OWNABLE_DOCS: dict[str, dict[str, str]] = {
    "ta": {
        "aadhaar_active": "ஆதார் கார்டு (செயலில் உள்ள மொபைல் OTP)",
        "aadhaar_old_addr": "ஆதார் கார்டு (பழைய முகவரி, மொபைல் இணைப்பு)",
        "parent_aadhaar": "பெற்றோர் / துணை ஆதார் (தற்போதைய முகவரி)",
        "tenth_cert": "10-ஆம் வகுப்பு மதிப்பெண் சான்றிதழ்",
        "birth_cert": "பிறப்பு சான்றிதழ்",
        "pan_card": "பான் கார்டு",
        "voter_id": "வாக்காளர் அட்டை (EPIC)",
        "utility_bill": "மின் / குடிநீர் / எரிவாயு ரசீது (<3 மாதம்)",
        "rent_agreement": "பதிவு செய்யப்பட்ட வாடகை ஒப்பந்தம்",
        "bank_passbook": "வங்கி பாஸ்புக் (புகைப்படம் & முகவரியுடன்)",
        "ration_card": "ரேஷன் கார்டு",
        "passport": "இந்திய பாஸ்போர்ட்",
        "learners_licence": "செல்லுபடியாகும் பழகுநர் உரிமம் (30+ நாட்கள்)",
    },
    "hi": {
        "aadhaar_active": "आधार कार्ड (सक्रिय मोबाइल OTP सहित)",
        "aadhaar_old_addr": "आधार कार्ड (पुराना पता, मोबाइल लिंक)",
        "parent_aadhaar": "माता-पिता / जीवनसाथी का आधार (वर्तमान पता)",
        "tenth_cert": "कक्षा 10वीं / SSC मार्कशीट",
        "birth_cert": "जन्म प्रमाण पत्र",
        "pan_card": "पैन कार्ड",
        "voter_id": "वोटर आईडी (EPIC)",
        "utility_bill": "बिजली / पानी / गैस बिल (<3 माह)",
        "rent_agreement": "पंजीकृत किराया समझौता",
        "bank_passbook": "बैंक पासबुक (फोटो और पता सहित)",
        "ration_card": "राशन कार्ड",
        "passport": "भारतीय पासपोर्ट",
        "learners_licence": "वैध लर्निंग लाइसेंस (30+ दिन पुराना)",
    },
}

LOCALIZED_TARGET_SERVICES: dict[str, dict[str, str]] = {
    "ta": {
        "driving_license_ll": "ஓட்டுநர் உரிமம் (பழகுநர் உரிமம் - LL)",
        "driving_license_dl": "நிரந்தர ஓட்டுநர் உரிமம் (Permanent DL)",
        "passport_fresh": "புதிய இந்திய பாஸ்போர்ட் (வயது 18+)",
        "pan_instant": "உடனடி இ-பான் / பான் கார்டு",
        "voter_new": "வாக்காளர் அட்டை (Form 6)",
        "aadhaar_addr": "ஆதார் முகவரி மாற்றம்",
        "income_cert": "வருமான சான்றிதழ்",
    },
    "hi": {
        "driving_license_ll": "ड्राइविंग लाइसेंस (लर्निंग लाइसेंस - LL)",
        "driving_license_dl": "स्थायी ड्राइविंग लाइसेंस (Permanent DL)",
        "passport_fresh": "नया भारतीय पासपोर्ट (वयस्क)",
        "pan_instant": "इंस्टेंट ई-पैन / पैन कार्ड",
        "voter_new": "वोटर आईडी (Form 6)",
        "aadhaar_addr": "आधार पता अपडेट",
        "income_cert": "आय प्रमाण पत्र",
    },
}

LOCALIZED_RESCUE_TITLES: dict[str, dict[str, str]] = {
    "ta": {
        "passport_pv_adverse": "பாஸ்போர்ட்: காவல்துறை சரிபார்ப்பு (PV) நிலுவை / சிக்கல்",
        "dl_ll_expired": "ஓட்டுநர் உரிமம்: LL காலாவதி (180 நாட்களுக்குப் பின்)",
        "pan_aadhaar_mismatch": "பான்–ஆதார் இணைப்பு தோல்வி (பெயர் / பிறந்த தேதி பிழை)",
        "aadhaar_no_mobile": "ஆதார்: மொபைல் எண் இணைக்கப்படவில்லை / நிராகரிப்பு",
        "state_cert_delay": "மாநில சான்றிதழ் தாமதம் / வருவாய் அலுவலக நிறுத்தம்",
    },
    "hi": {
        "passport_pv_adverse": "पासपोर्ट: पुलिस वेरिफिकेशन (PV) लंबित / प्रतिकूल",
        "dl_ll_expired": "ड्राइविंग लाइसेंस: लर्निंग लाइसेंस समाप्त (180 दिन बाद)",
        "pan_aadhaar_mismatch": "पैन–आधार लिंक विफल (नाम / जन्मतिथि अंतर)",
        "aadhaar_no_mobile": "आधार: मोबाइल नंबर लिंक नहीं / अस्वीकृत",
        "state_cert_delay": "राज्य प्रमाण पत्र देरी / तहसील कार्यालय पर रुका",
    },
}


def get_localized_label(table: dict[str, dict[str, str]], lang: str, key: str, default: str) -> str:
    """Return a localized label for Tamil/Hindi or fall back cleanly to English default."""
    return table.get(lang, {}).get(key, default)


LOCALIZED_STATE_OVERLAYS: dict[str, dict[str, dict[str, str]]] = {
    "ta": {
        "Tamil Nadu": {
            "edistrict_name": "தமிழ்நாடு இ-சேவை (TNeGA)",
            "verifying_chain": "கிராம நிர்வாக அலுவலர் (VAO) -> வருவாய் ஆய்வாளர் (RI) -> வட்டாட்சியர் (Tahsildar)",
            "fee_note": "இ-சேவை / குடிமக்கள் உள்நுழைவு கட்டணம் பொதுவாக ₹60 (முதல் பட்டதாரி போன்ற சலுகைகள் விலக்கு பெறலாம்).",
        },
        "Puducherry": {
            "edistrict_name": "இ-மாவட்டம் புதுச்சேரி (e-District Puducherry)",
            "verifying_chain": "VAO -> வருவாய் ஆய்வாளர் -> வட்டாட்சியர்",
            "fee_note": "பொது சேவை மையக் கட்டணம் பொதுவாக ₹25–₹50.",
        },
        "__default__": {
            "edistrict_name": "மாநில ServicePlus / e-District போர்டல்",
            "verifying_chain": "உள்ளூர் வருவாய் அலுவலர் (VAO / Patwari / Mandal) -> வட்டாட்சியர் / SDM",
            "fee_note": "அதிகாரப்பூர்வ போர்டல் / CSC கட்டணம் பொதுவாக ₹0–₹100.",
        },
    },
    "hi": {
        "__default__": {
            "edistrict_name": "राज्य ServicePlus / ई-डिस्ट्रिक्ट पोर्टल",
            "verifying_chain": "स्थानीय राजस्व अधिकारी (पटवारी / लेखपाल / VAO) -> तहसीलदार / SDM",
            "fee_note": "आधिकारिक पोर्टल / CSC शुल्क सामान्यतः ₹0–₹100 होता है।",
        },
    },
}

LOCALIZED_LIFE_EVENT_SUMMARIES: dict[str, dict[str, str]] = {
    "ta": {
        "turned_18": "அலைச்சலின்றி குறைந்த நேரத்தில் பான், வாக்காளர் அட்டை, ஓட்டுநர் உரிமம் மற்றும் பாஸ்போர்ட் பெறுவதற்கான சரியான வரிசை.",
        "moved_city": "'என் பெயரில் மின் ரசீது இல்லை' என்ற சிக்கலை குடும்பத் தலைவர் (HoF) ஆதார் மூலம் தீர்க்கும் வழிமுறை.",
        "newborn_child": "பிறப்பு சான்றிதழ், பால் ஆதார், ரேஷன் கார்டு மற்றும் சிறார் பாஸ்போர்ட் ஆகியவற்றை பெற்றோருடன் இணைத்துப் பெறும் வரிசை.",
        "marriage_update": "திருமணத்திற்குப் பின் ரேஷன் கார்டு தடை மற்றும் ஆதார்–பான் பெயர் பிழைகளைத் தவிர்க்கும் வரிசை.",
        "senior_60_plus": "40+/60+ வயதினருக்கான Form 1A மருத்துவ சான்றிதழ் மற்றும் 50+ பாஸ்போர்ட் Non-ECR சலுகைகளைக் காட்டுகிறது.",
    },
    "hi": {
        "turned_18": "बिना बार-बार दफ्तर जाए पैन, वोटर आईडी, ड्राइविंग लाइसेंस और पासपोर्ट पाने का सबसे छोटा कानूनी क्रम।",
        "moved_city": "बिना अपने नाम के बिजली बिल के भी मुखिया (HoF) आधार सहमति से पता बदलने की प्रक्रिया।",
        "newborn_child": "जन्म प्रमाण पत्र, बाल आधार, राशन कार्ड में नाम जोड़ना और नाबालिग पासपोर्ट का क्रमबद्ध प्लान।",
        "marriage_update": "विवाह के बाद राशन कार्ड ब्लॉकिंग और आधार-पैन मिलान त्रुटियों से बचने का सही क्रम।",
        "senior_60_plus": "40+/60+ उम्र के लिए Form 1A मेडिकल नियम और 50+ पासपोर्ट Non-ECR छूट की जानकारी।",
    },
}

LOCALIZED_LIFE_EVENT_MILESTONES: dict[str, dict[str, list[dict[str, str]]]] = {
    "ta": {
        "turned_18": [
            {
                "day": "நாள் 1",
                "owner": "நீங்கள் (தேவையானால் பெற்றோர் உடன்)",
                "title": "ஆதார் மொபைல் OTP & முழு DD/MM/YYYY பிறந்த தேதியைச் சரிபார்க்கவும்",
                "note": "மொபைல் எண் இணைக்கப்படவில்லை என்றால் ஆதார் மையத்தில் ஒருமுறை இணைத்தால் போதும்; மற்ற அனைத்து சேவைகளும் ஆன்லைனில் திறக்கும்.",
            },
            {
                "day": "நாள் 2",
                "owner": "நீங்கள்",
                "title": "இலவச உடனடி இ-பான் (ஆதார் OTP மூலம்) பெறவும்",
                "note": "~10 நிமிடத்தில் ₹0 கட்டணத்தில் கிடைக்கும் (பிளாஸ்டிக் கார்டு தேவைப்பட்டால் மட்டுமே ₹107 செலுத்த வேண்டும்).",
            },
            {
                "day": "நாள் 2",
                "owner": "நீங்கள்",
                "title": "புதிய வாக்காளராகப் பதிவு செய்யவும் (Form 6)",
                "note": "பிறந்த தேதிக்கு 10-ஆம் வகுப்பு / பிறப்பு சான்றிதழும், முகவரிக்கு ஆதார் / மின் ரசீதும் பயன்படுத்தவும்.",
            },
            {
                "day": "நாள் 3",
                "owner": "நீங்கள்",
                "title": "RTO செல்லாமல் பழகுநர் உரிமத்திற்கு (LL) விண்ணப்பிக்கவும்",
                "note": "வீட்டிலிருந்தே ஆன்லைன் LL தேர்வை எழுதலாம்; 180 நாட்கள் செல்லுபடியாகும்.",
            },
            {
                "day": "நாள் 33+",
                "owner": "நீங்கள்",
                "title": "நிரந்தர ஓட்டுநர் உரிமத்திற்கு (DL) மேம்படுத்தவும் (30 நாள் காத்திருப்பிற்குப் பின்)",
                "note": "LL பெற்றபின் குறைந்தது 30 நாட்கள் காத்திருக்க வேண்டும்; 180 நாட்களுக்குள் DL தேர்வு எழுதுங்கள்.",
            },
            {
                "day": "நாள் 35",
                "owner": "நீங்கள்",
                "title": "புதிய பெரியவர் பாஸ்போர்ட்டுக்கு விண்ணப்பிக்கவும் (10-ஆம் வகுப்பு மூலம் Non-ECR)",
                "note": "PSK சரிபார்ப்பிற்கு 10-ஆம் வகுப்பு மதிப்பெண் பட்டியல் + ஆதார் + உடனடி இ-பான் கொண்டு செல்லவும்.",
            },
        ],
        "moved_city": [
            {
                "day": "நாள் 1",
                "owner": "பெற்றோர் / துணை + நீங்கள்",
                "title": "குடும்பத் தலைவர் (HoF) ஒப்புதல் அல்லது வாடகை ஒப்பந்தம் மூலம் ஆதார் முகவரி மாற்றவும்",
                "note": "உங்கள் பெயரில் மின் ரசீது இல்லாவிட்டாலும், பெற்றோர் / துணை OTP ஒப்புதல் அளித்தால் ஆன்லைனில் முகவரி மாறும்.",
            },
            {
                "day": "நாள் 8",
                "owner": "நீங்கள்",
                "title": "வாக்காளர் தொகுதியை புதிய முகவரிக்கு மாற்றவும் (Form 8)",
                "note": "புதிய நகரத்தில் கூடுதல் உள்ளூர் முகவரிச் சான்றாகப் பயன்படும்.",
            },
            {
                "day": "நாள் 10",
                "owner": "நீங்கள்",
                "title": "ஆன்லைன் LL / DL முகவரி மாற்றத்திற்கு விண்ணப்பிக்கவும்",
                "note": "புதுப்பிக்கப்பட்ட ஆதார் e-KYC தானாகவே எடுத்துக்கொள்ளப்படும்.",
            },
            {
                "day": "நாள் 12",
                "owner": "நீங்கள்",
                "title": "பாஸ்போர்ட் மறு-வெளியீடு / புதிய விண்ணப்பம் (<1 ஆண்டு பழைய முகவரிகளைக் குறிப்பிடவும்)",
                "note": "முக்கியம்: புதிய முகவரியில் <1 ஆண்டு வசித்தால், கடந்த 12 மாத முகவரிகளைக் கட்டாயம் குறிப்பிடவும்.",
            },
        ],
        "newborn_child": [
            {
                "day": "நாள் 1–21",
                "owner": "மருத்துவமனை / பெற்றோர்",
                "title": "நகராட்சி பிறப்பு சான்றிதழ் பெறவும் (CRS போர்டல்)",
                "note": "பிறந்து 21 நாட்களுக்குள் இலவசம்; பால் ஆதார் மற்றும் சிறார் பாஸ்போர்ட்டுக்கு இதுவே அடிப்படை ஆவணம்.",
            },
            {
                "day": "நாள் 22",
                "owner": "பெற்றோரில் ஒருவர் + குழந்தை",
                "title": "பால் ஆதார் (நீல ஆதார், வயது < 5) பதிவு செய்யவும்",
                "note": "5 வயது வரை குழந்தைக்கு கைரேகை தேவையில்லை; பெற்றோரில் ஒருவரின் ஆதாருடன் இணைக்கப்படும்.",
            },
            {
                "day": "நாள் 25",
                "owner": "குடும்பத் தலைவர்",
                "title": "குடும்ப ரேஷன் கார்டில் குழந்தையின் பெயரைச் சேர்க்கவும் (NFSA)",
                "note": "பிறப்பு சான்றிதழ் + பால் ஆதார் + குடும்பத் தலைவர் ஆதார் கொண்டு செல்லவும்.",
            },
            {
                "day": "நாள் 30",
                "owner": "இரு பெற்றோர்கள் + குழந்தை",
                "title": "சிறார் பாஸ்போர்ட்டுக்கு விண்ணப்பிக்கவும் (Annexure D)",
                "note": "பெற்றோரில் ஒருவரிடம் தெளிவான PV உடன் செல்லுபடியாகும் பாஸ்போர்ட் இருந்தால் காவல்துறை சரிபார்ப்பு பெரும்பாலும் தேவையில்லை.",
            },
        ],
        "marriage_update": [
            {
                "day": "நாள் 1",
                "owner": "தம்பதியர் இருவரும்",
                "title": "பதிவு செய்யப்பட்ட திருமணச் சான்றிதழ் பெறவும்",
                "note": "பெயர் மாற்றம், HoF ஆதார் மற்றும் பாஸ்போர்ட்டில் துணை பெயர் சேர்ப்பதற்கான அடிப்படை ஆவணம்.",
            },
            {
                "day": "நாள் 7",
                "owner": "துணை + நீங்கள்",
                "title": "ஆதார் முகவரி / பெயர் புதுப்பிக்கவும் (HoF அல்லது திருமணச் சான்றிதழ் மூலம்)",
                "note": "ஆதார்–பான் இணைப்பு பாதிக்கப்படாமல் இருக்க, பானுக்கு முன் ஆதாரை முதலில் புதுப்பிக்கவும்.",
            },
            {
                "day": "நாள் 15",
                "owner": "நீங்கள்",
                "title": "பான் பெயரைப் பொருத்தவும் (ஆதாரில் பெயர் மாற்றியிருந்தால் மட்டும்)",
                "note": "பெயரை மாற்றவில்லை என்றால் இதைத் தவிர்க்கலாம்.",
            },
            {
                "day": "நாள் 20",
                "owner": "பெற்றோர் + நீங்கள்",
                "title": "பெற்றோர் ரேஷன் கார்டில் நீக்கல் சான்றிதழ் பெற்று -> துணை கார்டில் சேரவும்",
                "note": "முக்கியம்: பெற்றோர் கார்டில் உங்கள் ஆதார் இருந்தால் புதிய கார்டில் சேர்க்க NFSA நிராகரிக்கும்.",
            },
            {
                "day": "நாள் 25",
                "owner": "நீங்கள்",
                "title": "துணை பெயர் / புதிய முகவரியுடன் பாஸ்போர்ட் மறு-வெளியீடு செய்யவும்",
                "note": "திருமணச் சான்றிதழ் + துணையின் பாஸ்போர்ட் நகல் (இருந்தால்) எடுத்துச் செல்லவும்.",
            },
        ],
        "senior_60_plus": [
            {
                "day": "நாள் 1",
                "owner": "விண்ணப்பதாரர் + MBBS மருத்துவர்",
                "title": "Form 1A மருத்துவச் சான்றிதழ் பெறவும் (40+/60+ DL புதுப்பிப்புக்குக் கட்டாயம்)",
                "note": "முக்கியம்: 40 வயதுக்கு மேற்பட்டவர்களுக்கு MBBS மருத்துவர் கையொப்பமிட்ட Form 1A கட்டாயம்.",
            },
            {
                "day": "நாள் 3",
                "owner": "விண்ணப்பதாரர்",
                "title": "பாஸ்போர்ட் மறு-வெளியீடு (50+ வயதில் தானாகவே Non-ECR)",
                "note": "50 வயதுக்கு மேற்பட்டவர்களுக்கு 10-ஆம் வகுப்பு சான்றிதழ் இல்லாமலேயே Non-ECR தகுதி கிடைக்கும்.",
            },
            {
                "day": "நாள் 5",
                "owner": "விண்ணப்பதாரர்",
                "title": "ஆதார் மொபைல்/கைரேகை புதுப்பிப்பு + ஆயுஷ்மான் / ஓய்வூதிய e-KYC",
                "note": "வீட்டிலிருந்தே Jeevan Pramaan வாழ்க்கைச் சான்றிதழ் & மூத்த குடிமக்கள் மருத்துவச் சலுகைகளைப் பெற உதவும்.",
            },
        ],
    },
    "hi": {
        "turned_18": [
            {
                "day": "दिन 1",
                "owner": "आप (आवश्यक हो तो अभिभावक के साथ)",
                "title": "आधार मोबाइल OTP और पूर्ण DD/MM/YYYY जन्मतिथि सत्यापित करें",
                "note": "मोबाइल लिंक न हो तो आधार केंद्र पर एक बार लिंक कराएं; इसके बाद बाकी सभी सेवाएँ ऑनलाइन खुल जाती हैं।",
            },
            {
                "day": "दिन 2",
                "owner": "आप",
                "title": "मुफ़्त इंस्टेंट ई-पैन (आधार OTP से) प्राप्त करें",
                "note": "~10 मिनट में ₹0 शुल्क पर जारी होता है (प्लास्टिक कार्ड चाहिए तभी ₹107 दें)।",
            },
            {
                "day": "दिन 2",
                "owner": "आप",
                "title": "नए मतदाता के रूप में पंजीकरण करें (Form 6)",
                "note": "जन्मतिथि के लिए 10वीं मार्कशीट / जन्म प्रमाण पत्र और पते के लिए आधार / बिजली बिल उपयोग करें।",
            },
            {
                "day": "दिन 3",
                "owner": "आप",
                "title": "फेसलेस लर्निंग लाइसेंस (LL) के लिए आवेदन करें",
                "note": "घर बैठे ऑनलाइन LL टेस्ट दें; यह 180 दिनों तक वैध रहता है।",
            },
            {
                "day": "दिन 33+",
                "owner": "आप",
                "title": "स्थायी ड्राइविंग लाइसेंस (DL) में अपग्रेड करें (30 दिन प्रतीक्षा के बाद)",
                "note": "LL जारी होने के बाद कम से कम 30 दिन की प्रतीक्षा अनिवार्य है; 180 दिन के भीतर टेस्ट दें।",
            },
            {
                "day": "दिन 35",
                "owner": "आप",
                "title": "नए वयस्क पासपोर्ट के लिए आवेदन करें (10वीं पास से Non-ECR)",
                "note": "PSK सत्यापन के लिए 10वीं मार्कशीट + आधार + इंस्टेंट ई-पैन साथ ले जाएँ।",
            },
        ],
        "moved_city": [
            {
                "day": "दिन 1",
                "owner": "माता-पिता / जीवनसाथी + आप",
                "title": "मुखिया (HoF) सहमति या किराया समझौते से आधार पता बदलें",
                "note": "आपके नाम पर बिल न होने पर भी माता-पिता/जीवनसाथी OTP से पता साझा करने की मंजूरी दे सकते हैं।",
            },
            {
                "day": "दिन 8",
                "owner": "आप",
                "title": "मतदाता निर्वाचन क्षेत्र नए शहर में स्थानांतरित करें (Form 8)",
                "note": "यह आपके नए शहर में एक अतिरिक्त स्थानीय पता प्रमाण बन जाता है।",
            },
            {
                "day": "दिन 10",
                "owner": "आप",
                "title": "फेसलेस LL / DL पता परिवर्तन आवेदन करें",
                "note": "अपडेट किया गया आधार e-KYC अपने आप लागू हो जाता है।",
            },
            {
                "day": "दिन 12",
                "owner": "आप",
                "title": "पासपोर्ट री-इश्यू / नया आवेदन (<1 वर्ष के पुराने पते दर्ज करें)",
                "note": "महत्वपूर्ण: यदि नए पते पर <1 वर्ष हुआ है, तो पिछले 12 महीनों के सभी पते अवश्य भरें।",
            },
        ],
        "newborn_child": [
            {
                "day": "दिन 1–21",
                "owner": "अस्पताल / माता-पिता",
                "title": "नगर निगम जन्म प्रमाण पत्र प्राप्त करें (CRS पोर्टल)",
                "note": "जन्म के 21 दिनों के भीतर निःशुल्क; बाल आधार व नाबालिग पासपोर्ट का मूल आधार दस्तावेज़।",
            },
            {
                "day": "दिन 22",
                "owner": "माता या पिता + शिशु",
                "title": "बाल आधार (नीला आधार, उम्र < 5 वर्ष) बनवाएँ",
                "note": "5 वर्ष तक बच्चे के बायोमेट्रिक्स नहीं लिए जाते; एक अभिभावक के आधार से जोड़ा जाता है।",
            },
            {
                "day": "दिन 25",
                "owner": "परिवार के मुखिया",
                "title": "परिवार के राशन कार्ड में बच्चे का नाम जोड़ें (NFSA)",
                "note": "जन्म प्रमाण पत्र + बाल आधार + मुखिया का आधार साथ रखें।",
            },
            {
                "day": "दिन 30",
                "owner": "दोनों माता-पिता + बच्चा",
                "title": "नाबालिग पासपोर्ट के लिए आवेदन करें (Annexure D)",
                "note": "यदि कम से कम एक अभिभावक के पास स्पष्ट PV वाला वैध पासपोर्ट है, तो पुलिस वेरिफिकेशन प्रायः नहीं होता।",
            },
        ],
        "marriage_update": [
            {
                "day": "दिन 1",
                "owner": "दोनों जीवनसाथी",
                "title": "पंजीकृत विवाह प्रमाण पत्र प्राप्त करें",
                "note": "उपनाम बदलाव, HoF आधार और पासपोर्ट में जीवनसाथी का नाम जोड़ने का मुख्य प्रमाण।",
            },
            {
                "day": "दिन 7",
                "owner": "जीवनसाथी + आप",
                "title": "आधार पता / नाम अपडेट करें (HoF या विवाह प्रमाण पत्र से)",
                "note": "पैन से पहले आधार अपडेट करें ताकि आधार-पैन लिंक सुरक्षित रहे।",
            },
            {
                "day": "दिन 15",
                "owner": "आप",
                "title": "पैन में नाम अपडेट करें (केवल तभी जब आधार में उपनाम बदला हो)",
                "note": "यदि नाम नहीं बदला है तो इस चरण को छोड़ दें।",
            },
            {
                "day": "दिन 20",
                "owner": "माता-पिता + आप",
                "title": "माता-पिता के राशन कार्ड से नाम कटवाएँ -> जीवनसाथी के कार्ड में जोड़ें",
                "note": "महत्वपूर्ण: पुराने कार्ड में आधार सक्रिय रहते हुए नया राशन कार्ड आवेदन अस्वीकृत हो जाता है।",
            },
            {
                "day": "दिन 25",
                "owner": "आप",
                "title": "जीवनसाथी का नाम / नए पते के साथ पासपोर्ट री-इश्यू कराएँ",
                "note": "विवाह प्रमाण पत्र + जीवनसाथी के पासपोर्ट की प्रति (यदि उपलब्ध हो) साथ ले जाएँ।",
            },
        ],
        "senior_60_plus": [
            {
                "day": "दिन 1",
                "owner": "आवेदक + MBBS डॉक्टर",
                "title": "Form 1A मेडिकल सर्टिफिकेट बनवाएँ (40+/60+ DL नवीनीकरण हेतु अनिवार्य)",
                "note": "महत्वपूर्ण: 40+ उम्र होने पर MBBS डॉक्टर द्वारा हस्ताक्षरित Form 1A सख्ती से अनिवार्य है।",
            },
            {
                "day": "दिन 3",
                "owner": "आवेदक",
                "title": "पासपोर्ट री-इश्यू (50+ उम्र पर स्वतः Non-ECR)",
                "note": "50+ नागरिकों को कक्षा 10वीं प्रमाण पत्र के बिना भी स्वतः Non-ECR श्रेणी मिलती है।",
            },
            {
                "day": "दिन 5",
                "owner": "आवेदक",
                "title": "आधार मोबाइल/बायोमेट्रिक सिंक + वरिष्ठ / आयुष्मान लाभ",
                "note": "इससे जीवन प्रमाण डिजिटल लाइफ सर्टिफिकेट और वरिष्ठ स्वास्थ्य e-KYC आसान हो जाती है।",
            },
        ],
    },
}

LOCALIZED_UNLOCK_ACTIONS: dict[str, dict[str, dict[str, str]]] = {
    "ta": {
        "Update Aadhaar Address via Head-of-Family (HoF)": {
            "title": "குடும்பத் தலைவர் (HoF) ஒப்புதல் மூலம் ஆதார் முகவரியை மாற்றவும்",
            "cost_and_time": "₹75 · ~5–10 நாட்கள் (ஆன்லைன்)",
            "tip": "உங்கள் பெயரில் ரசீதுகள் இல்லாவிட்டால், பெற்றோர் / துணை OTP மூலம் ஆன்லைனில் முகவரி மாற்றத்திற்கு ஒப்புதல் அளிக்கலாம்.",
        },
        "Update Aadhaar Address using Utility Bill / Rent / Bank Passbook": {
            "title": "மின் ரசீது / வாடகை ஒப்பந்தம் / வங்கி பாஸ்புக் மூலம் ஆதார் முகவரியை மாற்றவும்",
            "cost_and_time": "₹75 · ~5–10 நாட்கள் (ஆன்லைன்)",
            "tip": "ஆதாரில் தற்போதைய முகவரி + மொபைல் OTP வந்தால், இ-பான், LL, வாக்காளர் அட்டை, பாஸ்போர்ட் அனைத்தும் எளிதாகக் கிடைக்கும்.",
        },
        "Get Free Instant e-PAN (Aadhaar e-KYC)": {
            "title": "இலவச உடனடி இ-பான் பெறவும் (ஆதார் e-KYC)",
            "cost_and_time": "இலவசம் (₹0) · ~10 நிமிடங்கள்",
            "tip": "ஆதாரில் முழு பிறந்த தேதியும் செயலில் உள்ள மொபைலும் இருந்தால் எந்த நகலும் பதிவேற்றத் தேவையில்லை.",
        },
        "Apply for Physical PAN Card (Form 49A)": {
            "title": "பிளாஸ்டிக் பான் கார்டுக்கு விண்ணப்பிக்கவும் (Form 49A)",
            "cost_and_time": "₹101–₹107 · ~10–15 நாட்கள்",
            "tip": "ஆதார் கார்டு ஒன்றே அடையாளம், முகவரி மற்றும் பிறந்த தேதி சான்றாகப் பயன்படும்.",
        },
        "Register for Voter ID (Form 6)": {
            "title": "வாக்காளர் அட்டைக்குப் பதிவு செய்யவும் (Form 6)",
            "cost_and_time": "இலவசம் (₹0) · BLO சரிபார்ப்பு ~2–4 வாரங்கள்",
            "tip": "கிடைத்தவுடன் e-EPIC அட்டை பாஸ்போர்ட் / DL முகவரிச் சான்றாகவும் பயன்படும்.",
        },
        "Apply for Faceless Learner's Licence (LL)": {
            "title": "RTO செல்லாமல் பழகுநர் உரிமத்திற்கு (LL) விண்ணப்பிக்கவும்",
            "cost_and_time": "₹150–₹200 · அதே நாளில் ஆன்லைன் LL தேர்வு",
            "tip": "ஆதார் மொபைல் OTP இருந்தால் RTO அலுவலகம் செல்லத் தேவையில்லை.",
        },
        "Upgrade Learner's Licence to Permanent DL": {
            "title": "பழகுநர் உரிமத்தை நிரந்தர DL-ஆக மேம்படுத்தவும்",
            "cost_and_time": "சுமார் ₹700 · முதலில் LL-ஐ 30+ நாட்கள் வைத்திருக்க வேண்டும்",
            "tip": "LL பெற்ற நாளிலிருந்து குறைந்தது 30 நாட்கள் கழித்தே நிரந்தர ஓட்டுநர் தேர்வுக்குப் பதிவு செய்ய முடியும்.",
        },
        "Apply for Fresh Indian Passport (Adult)": {
            "title": "புதிய இந்திய பாஸ்போர்ட்டுக்கு விண்ணப்பிக்கவும் (பெரியவர்)",
            "cost_and_time": "₹2,500 சாதாரணம் · PSK சந்திப்பு + காவல்துறை சரிபார்ப்பு",
            "tip": "10-ஆம் வகுப்பு மதிப்பெண் பட்டியல் சேர்த்தால் தானாகவே Non-ECR (ECNR) தகுதி கிடைக்கும்.",
        },
        "Apply for State Income Certificate": {
            "title": "மாநில வருமான சான்றிதழுக்கு விண்ணப்பிக்கவும்",
            "cost_and_time": "₹15–₹100 · ~7–15 நாட்கள் (வட்டாட்சியர் சரிபார்ப்பு)",
            "tip": "கையொப்பமிட்ட வருமான சுய-உறுதிமொழி + ரேஷன் கார்டு / சம்பள ரசீது இணைக்கவும்.",
        },
    },
    "hi": {
        "Update Aadhaar Address via Head-of-Family (HoF)": {
            "title": "परिवार के मुखिया (HoF) की सहमति से आधार पता अपडेट करें",
            "cost_and_time": "₹75 · ~5–10 दिन (ऑनलाइन)",
            "tip": "यदि आपके नाम पर कोई बिल नहीं है, तो माता-पिता/जीवनसाथी OTP के ज़रिए आपका पता ऑनलाइन मंजूर कर सकते हैं।",
        },
        "Update Aadhaar Address using Utility Bill / Rent / Bank Passbook": {
            "title": "बिजली बिल / किराया समझौता / बैंक पासबुक से आधार पता अपडेट करें",
            "cost_and_time": "₹75 · ~5–10 दिन (ऑनलाइन)",
            "tip": "आधार में नया पता व सक्रिय मोबाइल OTP आने पर ई-पैन, LL, वोटर आईडी और पासपोर्ट आसान हो जाते हैं।",
        },
        "Get Free Instant e-PAN (Aadhaar e-KYC)": {
            "title": "मुफ़्त इंस्टेंट ई-पैन प्राप्त करें (आधार e-KYC)",
            "cost_and_time": "निःशुल्क (₹0) · ~10 मिनट",
            "tip": "यदि आधार में पूर्ण जन्मतिथि और सक्रिय मोबाइल है तो किसी दस्तावेज़ अपलोड की जरूरत नहीं।",
        },
        "Apply for Physical PAN Card (Form 49A)": {
            "title": "भौतिक पैन कार्ड के लिए आवेदन करें (Form 49A)",
            "cost_and_time": "₹101–₹107 · ~10–15 दिन",
            "tip": "आधार कार्ड अकेले पहचान, पता और जन्मतिथि तीनों का काम करता है।",
        },
        "Register for Voter ID (Form 6)": {
            "title": "वोटर आईडी के लिए पंजीकरण करें (Form 6)",
            "cost_and_time": "निःशुल्क (₹0) · BLO सत्यापन ~2–4 सप्ताह",
            "tip": "जारी होने के बाद e-EPIC पासपोर्ट व DL में पता प्रमाण के रूप में भी काम आता है।",
        },
        "Apply for Faceless Learner's Licence (LL)": {
            "title": "फेसलेस लर्निंग लाइसेंस (LL) के लिए आवेदन करें",
            "cost_and_time": "₹150–₹200 · उसी दिन ऑनलाइन LL टेस्ट",
            "tip": "सक्रिय आधार मोबाइल OTP के साथ RTO जाने की आवश्यकता नहीं होती।",
        },
        "Upgrade Learner's Licence to Permanent DL": {
            "title": "लर्निंग लाइसेंस को स्थायी DL में अपग्रेड करें",
            "cost_and_time": "लगभग ₹700 · पहले LL कम से कम 30+ दिन पुराना हो",
            "tip": "RTO ड्राइविंग टेस्ट बुक करने से पहले LL जारी हुए 30 दिन पूरे होना आवश्यक है।",
        },
        "Apply for Fresh Indian Passport (Adult)": {
            "title": "नए भारतीय पासपोर्ट के लिए आवेदन करें (वयस्क)",
            "cost_and_time": "₹2,500 सामान्य · PSK अपॉइंटमेंट + पुलिस वेरिफिकेशन",
            "tip": "10वीं की मार्कशीट जोड़ने से स्वतः Non-ECR (ECNR) दर्जा मिल जाता है।",
        },
        "Apply for State Income Certificate": {
            "title": "राज्य आय प्रमाण पत्र के लिए आवेदन करें",
            "cost_and_time": "₹15–₹100 · ~7–15 दिन (तहसीलदार सत्यापन)",
            "tip": "हस्ताक्षरित आय स्व-घोषणा + राशन कार्ड / वेतन पर्ची संलग्न करें।",
        },
    },
}

LOCALIZED_RESCUE_PLAYBOOKS: dict[str, dict[str, dict[str, Any]]] = {
    "ta": {
        "passport_pv_adverse": {
            "title": "பாஸ்போர்ட்: காவல்துறை சரிபார்ப்பு (PV) நிலுவை / சிக்கல்",
            "cause": "காவல்துறை வந்தபோது விண்ணப்பதாரர் இல்லாமல் இருந்திருக்கலாம், <1 ஆண்டு குடியிருந்து பழைய முகவரியைக் குறிப்பிடாமல் இருந்திருக்கலாம், அல்லது முகவரிச் சான்று வேறுபட்டிருக்கலாம்.",
            "steps": [
                "passportindia.gov.in தளத்தில் உள்நுழைந்து -> 'Track Application Status' பகுதியில் சரியான Police Verification குறிப்பைப் பார்க்கவும்.",
                "மண்டல பாஸ்போர்ட் அலுவலகத்தின் (RPO) Enquiry Counter சந்திப்பிற்கு முன்பதிவு செய்யுங்கள் (மீண்டும் புதிய விண்ணப்பம் சமர்ப்பிக்க வேண்டாம்!).",
                "தற்போதைய முகவரிச் சான்றுகள் + கடந்த 1 ஆண்டு பழைய முகவரிச் சான்றுகள் + வாடகை வீடு எனில் வீட்டு உரிமையாளர்/அண்டை வீட்டார் ஒப்புதல் எடுத்துச் செல்லவும்.",
                "RPO அலுவலகத்தில் எழுத்துப்பூர்வ விளக்கம் அளித்து Re-Police Verification கோரவும்.",
            ],
            "escalation": "காவல்துறை வருகைக்குப் பிறகும் 30 நாட்களுக்கு மேல் நிலுவையில் இருந்தால் CPGRAMS (pgportal.gov.in -> Ministry of External Affairs) மூலம் புகார் அளிக்கலாம்.",
        },
        "dl_ll_expired": {
            "title": "ஓட்டுநர் உரிமம்: LL காலாவதி (180 நாட்களுக்குப் பின்)",
            "cause": "6 மாத (180 நாள்) LL செல்லுபடியாகும் காலத்திற்குள் நிரந்தர ஓட்டுநர் உரிமத் தேர்வில் தேர்ச்சி பெறாததால் ஏற்பட்டது.",
            "steps": [
                "காலாவதியான LL-ஐப் புதுப்பிக்க முடியாது—sarathi.parivahan.gov.in தளத்தில் புதிய Learner's Licence-க்கு விண்ணப்பிக்க வேண்டும்.",
                "'Application for New Learner Licence' தேர்ந்தெடுத்து -> உங்கள் மாநிலத்தில் கேட்டால் 'Hold Expired LL' என்பதைத் டிக் செய்யவும்.",
                "LL கட்டணத்தை (~₹150–₹200) மீண்டும் செலுத்தி LL தேர்வை எழுதவும்.",
                "குறிப்பு: புதிய LL செயல்படுத்தப்பட்ட பிறகு நிரந்தர DL தேர்வுக்குப் பதிவு செய்யலாம் (30 நாள் காத்திருப்பு மீண்டும் பொருந்துமா என்பதை மாநில RTO விதியில் சரிபார்க்கவும்).",
            ],
            "escalation": "மாநில போக்குவரத்து ஆணையர் / Parivahan உதவி மையம்.",
        },
        "pan_aadhaar_mismatch": {
            "title": "பான்–ஆதார் இணைப்பு தோல்வி (பெயர் / பிறந்த தேதி பிழை)",
            "cause": "பான் தரவுத்தளத்திற்கும் UIDAI ஆதாரிற்கும் இடையே பெயர், பிறந்த தேதி அல்லது பாலினம் வேறுபடுவதால் இணைப்பு தோல்வியடைகிறது.",
            "steps": [
                "e-Aadhaar PDF மற்றும் PAN கார்டில் உள்ள பெயர் எழுத்துக்களையும் DD/MM/YYYY பிறந்த தேதியையும் ஒப்பிடவும்.",
                "ஆதாரில் பிழை இருந்தால்: myaadhaar.uidai.gov.in மூலம் (அல்லது DOB/பெயருக்கு ஆதார் சேவா கேந்திரா) புதுப்பிக்கவும்.",
                "பானில் பிழை இருந்தால்: Protean (NSDL) அல்லது UTIITSL தளத்தில் ஆதார் e-KYC மூலம் PAN திருத்தம் சமர்ப்பிக்கவும்.",
                "தரவு ஒத்திசைவதற்கு 7–10 நாட்கள் காத்திருந்து, பின்னர் incometax.gov.in தளத்தில் 'Link Aadhaar' முயற்சிக்கவும்.",
            ],
            "escalation": "Protean / Income Tax e-Nivaran குறைதீர் போர்டல்.",
        },
        "aadhaar_no_mobile": {
            "title": "ஆதார்: மொபைல் எண் இணைக்கப்படவில்லை / நிராகரிப்பு",
            "cause": "செயலில் உள்ள மொபைல் எண் இணைக்கப்படாததால் ஆன்லைன் e-KYC சேவைகள் (LL, உடனடி இ-பான், ஆன்லைன் ஆதார் முகவரி மாற்றம்) வேலை செய்யாது.",
            "steps": [
                "மொபைல் எண் இணைப்பு/மாற்றத்தை ஆன்லைனில் செய்ய முடியாது—அங்கீகரிக்கப்பட்ட ஆதார் சேவா கேந்திரா, வங்கி அல்லது தபால் அலுவலகத்திற்கு நேரில் செல்லவும்.",
                "appointments.uidai.gov.in தளத்தில் 'Aadhaar Update' -> 'Mobile Number' ஸ்லாட் முன்பதிவு செய்யலாம்.",
                "மொபைல் எண் இணைப்பதற்கு மட்டும் ஆவணங்கள் எதுவும் தேவையில்லை—உங்கள் கைரேகை/கண் சரிபார்ப்பும் ₹75 கட்டணமும் போதும்.",
                "புதுப்பிப்பு பொதுவாக 48–72 மணி நேரத்தில் செயல்படுத்தப்படும் (URN மூலம் கண்காணிக்கவும்).",
            ],
            "escalation": "UIDAI இலவச எண் 1947 அல்லது myaadhaar.uidai.gov.in Grievance.",
        },
        "state_cert_delay": {
            "title": "மாநில சான்றிதழ் தாமதம் / வருவாய் அலுவலக நிறுத்தம்",
            "cause": "VAO / RI / வட்டாட்சியர் கள ஆய்வு நிலுவை, மங்கலான ஸ்கேன் அல்லது சுய-உறுதிமொழி / வாரிசு சான்று இல்லாமை.",
            "steps": [
                "உங்கள் விண்ணப்ப எண் (Application Reference Number) கொண்டு மாநில இ-சேவை / e-District தளத்தில் அதிகாரியின் குறிப்பைப் பார்க்கவும்.",
                "'Query / Send Back' எனக் குறிக்கப்பட்டிருந்தால், புதிய விண்ணப்பம் போட்டு மீண்டும் பணம் செலுத்தாமல் உங்கள் உள்நுழைவிலேயே கோரப்பட்ட தெளிவான ஸ்கேனைப் பதிவேற்றவும்.",
                "அச்சிடப்பட்ட விண்ணப்ப ரசீது மற்றும் அசல் சான்றுகளுடன் உள்ளூர் VAO / தலத்தி / லேக்பாலைச் சந்தித்து கள ஒப்புதல் பெறவும்.",
                "மாநில பொதுச் சேவை உரிமைச் சட்டம் (RTPS SLA — பொதுவாக 15–21 நாட்கள்) தாண்டினால் ஆன்லைனில் First Appeal / CM தனிப்பிரிவில் புகார் செய்யவும்.",
            ],
            "escalation": "மாநில RTPS மேல்முறையீட்டு அதிகாரி / pgportal.gov.in.",
        },
    },
    "hi": {
        "passport_pv_adverse": {
            "title": "पासपोर्ट: पुलिस वेरिफिकेशन (PV) लंबित / प्रतिकूल",
            "cause": "पुलिस विजिट के समय आवेदक घर पर न हों, <1 वर्ष निवास का पिछला पता न भरा हो, या पता प्रमाण वर्तमान पते से मेल न खाता हो।",
            "steps": [
                "passportindia.gov.in पर लॉगिन करें -> 'Track Application Status' में पुलिस वेरिफिकेशन टिप्पणी देखें।",
                "क्षेत्रीय पासपोर्ट कार्यालय (RPO) के Enquiry Counter का अपॉइंटमेंट बुक करें (नया डुप्लीकेट आवेदन न करें!)।",
                "मूल वर्तमान पता प्रमाण + पिछले 1 वर्ष के पते के प्रमाण + किरायेदार हों तो मकान मालिक/पड़ोसी की पुष्टि साथ ले जाएँ।",
                "RPO में लिखित स्पष्टीकरण जमा कर Re-Police Verification शुरू कराएँ।",
            ],
            "escalation": "पुलिस विजिट के 30+ दिन बाद भी लंबित हो तो CPGRAMS (pgportal.gov.in -> विदेश मंत्रालय) पर शिकायत करें।",
        },
        "dl_ll_expired": {
            "title": "ड्राइविंग लाइसेंस: लर्निंग लाइसेंस समाप्त (180 दिन बाद)",
            "cause": "6 माह (180 दिन) की LL वैधता अवधि के भीतर स्थायी DL टेस्ट पास नहीं हो पाया।",
            "steps": [
                "समाप्त हो चुके LL का नवीनीकरण नहीं होता—आपको sarathi.parivahan.gov.in पर नए लर्निंग लाइसेंस के लिए आवेदन करना होगा।",
                "'Application for New Learner Licence' चुनें -> यदि राज्य पूछे तो 'Hold Expired LL' विकल्प टिक करें।",
                "LL शुल्क (~₹150–₹200) फिर से जमा करें और LL टेस्ट पूरा करें।",
                "नोट: नया LL सक्रिय होने के बाद स्थायी DL टेस्ट बुक कर सकते हैं (30-दिन प्रतीक्षा नियम अपने राज्य RTO में जांचें)।",
            ],
            "escalation": "राज्य परिवहन आयुक्त / Parivahan शिकायत हेल्पडेस्क।",
        },
        "pan_aadhaar_mismatch": {
            "title": "पैन–आधार लिंक विफल (नाम / जन्मतिथि अंतर)",
            "cause": "पैन डेटाबेस और UIDAI आधार में नाम, जन्मतिथि या लिंग अलग होने से लिंक विफल या पैन निष्क्रिय होता है।",
            "steps": [
                "e-Aadhaar PDF और पैन कार्ड पर सटीक स्पेलिंग व DD/MM/YYYY जन्मतिथि का मिलान करें।",
                "यदि आधार गलत है: myaadhaar.uidai.gov.in या आधार सेवा केंद्र पर जन्मतिथि/नाम अपडेट कराएँ।",
                "यदि पैन गलत है: Protean (NSDL) या UTIITSL पर आधार e-KYC के ज़रिए PAN सुधार आवेदन करें।",
                "डेटाबेस सिंक होने के लिए 7–10 दिन प्रतीक्षा करें, फिर incometax.gov.in पर 'Link Aadhaar' पुनः प्रयास करें।",
            ],
            "escalation": "Protean / आयकर विभाग e-Nivaran शिकायत पोर्टल।",
        },
        "aadhaar_no_mobile": {
            "title": "आधार: मोबाइल नंबर लिंक नहीं / अस्वीकृत",
            "cause": "सक्रिय मोबाइल नंबर लिंक न होने के कारण ऑनलाइन e-KYC सेवाएँ (फेसलेस DL, इंस्टेंट ई-पैन, ऑनलाइन आधार पता अपडेट) काम नहीं करतीं।",
            "steps": [
                "मोबाइल नंबर जोड़ना/बदलना ऑनलाइन नहीं हो सकता—नज़दीकी अधिकृत आधार सेवा केंद्र, बैंक या डाकघर जाएँ।",
                "appointments.uidai.gov.in पर 'Aadhaar Update' -> 'Mobile Number' स्लॉट बुक करें।",
                "केवल मोबाइल लिंकिंग के लिए कोई दस्तावेज़ नहीं चाहिए—बायोमेट्रिक सत्यापन और ₹75 शुल्क पर्याप्त है।",
                "अपडेट सामान्यतः 48–72 घंटों में सक्रिय हो जाता है (URN से ट्रैक करें)।",
            ],
            "escalation": "UIDAI टोल-फ्री 1947 या myaadhaar.uidai.gov.in Grievance।",
        },
        "state_cert_delay": {
            "title": "राज्य प्रमाण पत्र देरी / तहसील कार्यालय पर रुका",
            "cause": "तहसीलदार/लेखपाल/पटवारी स्थलीय सत्यापन बाकी होना, धुंधला स्कैन, या स्व-घोषणा/वंशावली प्रमाण की कमी।",
            "steps": [
                "अपने Application Reference Number से राज्य e-District पोर्टल पर अधिकारी की टिप्पणी (Remark) देखें।",
                "यदि 'Query / Send Back' दिखे तो नया आवेदन न भरें—अपने लॉगिन से मांगी गई स्पष्ट फ़ाइल अपलोड करें।",
                "आवेदन की प्रिंटेड पर्ची व मूल दस्तावेज़ लेकर स्थानीय लेखपाल / पटवारी / VAO से मिलें।",
                "यदि राज्य की लोक सेवा गारंटी (RTPS — सामान्यतः 15–21 दिन) सीमा पार हो गई है, तो ऑनलाइन प्रथम अपील / CM हेल्पलाइन में शिकायत दर्ज करें।",
            ],
            "escalation": "राज्य RTPS अपीलीय प्राधिकारी / pgportal.gov.in।",
        },
    },
}

LOCALIZED_PORTAL_PRESET_LABELS: dict[str, dict[str, str]] = {
    "ta": {
        "sarathi_photo": "சாரதி (ஓட்டுநர் உரிமம்) — விண்ணப்பதாரர் புகைப்படம்",
        "sarathi_sign": "சாரதி (ஓட்டுநர் உரிமம்) — கையொப்பப் படம்",
        "pan_photo": "Protean / UTIITSL பான் — புகைப்படம்",
        "eci_photo": "வாக்காளர் போர்டல் (Form 6) — புகைப்படம்",
    },
    "hi": {
        "sarathi_photo": "सारथी (ड्राइविंग लाइसेंस) — आवेदक फ़ोटो",
        "sarathi_sign": "सारथी (ड्राइविंग लाइसेंस) — हस्ताक्षर स्कैन",
        "pan_photo": "Protean / UTIITSL पैन — फ़ोटोग्राफ़",
        "eci_photo": "मतदाता पोर्टल (Form 6) — फ़ोटो",
    },
}


def get_localized_rescue_playbook(scenario_id: str, lang: str = "en") -> dict[str, Any]:
    """Return a copy of the rescue playbook localized for Tamil/Hindi or English fallback."""
    base = dict(RESCUE_PLAYBOOKS[scenario_id])
    loc = LOCALIZED_RESCUE_PLAYBOOKS.get(lang, {}).get(scenario_id)
    if loc:
        base.update(loc)
    return base


def get_localized_upload_preset_label(preset_id: str, lang: str = "en") -> str:
    """Return a localized upload preset label."""
    return LOCALIZED_PORTAL_PRESET_LABELS.get(lang, {}).get(preset_id, PORTAL_UPLOAD_PRESETS[preset_id]["label"])
