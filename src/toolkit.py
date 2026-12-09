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


def get_state_overlay(state: str | None) -> dict[str, Any] | None:
    """Return structured State/UT portal, officer chain, and rule overlay."""
    if not state or state == "Not specified":
        return None
    return STATE_OVERLAYS.get(state, DEFAULT_SERVICEPLUS_OVERLAY)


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
        cost_and_time="₹50 · ~5–10 days online",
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
        cost_and_time="₹50 · ~5–10 days online",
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
        cost_and_time="₹1,500 Normal · PSK appointment + Police Verification",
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


def solve_unlock_path(
    owned_doc_ids: set[str],
    target_service_id: str,
    state: str | None = None,
) -> dict[str, Any]:
    """Find whether the user can apply directly or the shortest multi-step document unlock chain."""
    initial = set(owned_doc_ids)
    # Also treat pan_card -> pan_instant and driving_license_ll -> learners_licence equivalently during planning
    if "pan_card" in initial:
        initial.add("pan_instant")

    direct_equivalents = (target_service_id, *EQUIVALENCE_MAP.get(target_service_id, ()))
    if any(eq in initial for eq in direct_equivalents):
        return {
            "status": "already_held",
            "steps": [],
            "missing_hints": [],
            "summary": f"You already have {TARGET_SERVICES.get(target_service_id, target_service_id)}.",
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
                overlay = get_state_overlay(state)
                return {
                    "status": "direct" if len(new_path) == 1 else "unlocked_chain",
                    "steps": new_path,
                    "missing_hints": [],
                    "state_overlay": overlay,
                    "summary": (
                        "You can apply directly right now!"
                        if len(new_path) == 1
                        else f"Found a {len(new_path)}-step legal unlock chain using what you already have."
                    ),
                }

            frozen = frozenset(next_set)
            if frozen not in visited:
                visited.add(frozen)
                queue.append((frozen, new_path))

    # Could not reach target with owned docs; identify missing requirement groups for target
    missing_hints: list[str] = []
    for action in UNLOCK_ACTIONS:
        if action.produces != target_service_id:
            continue
        for group in action.requires_any_groups:
            if not any(opt in initial for opt in group):
                labels = " OR ".join(OWNABLE_DOCS.get(opt, opt) for opt in group)
                missing_hints.append(labels)
        if missing_hints:
            break

    return {
        "status": "blocked",
        "steps": [],
        "missing_hints": missing_hints,
        "summary": "Need at least one foundational document before unlocking this service.",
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
) -> dict[str, Any]:
    """Detect Indian portal rejection risks across two documents (runs 100% locally)."""
    issues: list[dict[str, str]] = []

    t1 = _normalize_tokens(name_doc1)
    t2 = _normalize_tokens(name_doc2)

    if t1 and t2:
        if t1 != t2:
            initials1 = [x for x in t1 if len(x) == 1]
            initials2 = [x for x in t2 if len(x) == 1]
            if initials1 or initials2:
                issues.append(
                    {
                        "severity": "high",
                        "title": "Abbreviated Initial vs Expanded Name",
                        "detail": (
                            f"'{name_doc1.strip()}' vs '{name_doc2.strip()}': Passport Seva, PAN, and Aadhaar e-KYC "
                            "often reject abbreviated initials (e.g., 'S. Karthik' vs 'Karthik Subramanian')."
                        ),
                        "fix": "Expand initials consistently across Aadhaar/PAN or carry Gazette/Annexure E before PSK appointment.",
                    }
                )
            elif sorted(t1) == sorted(t2):
                issues.append(
                    {
                        "severity": "medium",
                        "title": "First / Surname Order Swap",
                        "detail": f"Tokens match but order differs ('{name_doc1.strip()}' vs '{name_doc2.strip()}').",
                        "fix": "Match First/Middle/Last name order carefully on Passport & PAN forms.",
                    }
                )
            else:
                ratio = SequenceMatcher(None, " ".join(t1), " ".join(t2)).ratio()
                if ratio >= 0.72:
                    issues.append(
                        {
                            "severity": "high",
                            "title": "Minor Spelling / Transliteration Variation",
                            "detail": (
                                f"Names look similar ({int(ratio * 100)}% match) but differ character-by-character. "
                                "Automated Aadhaar-PAN linking and e-KYC require exact spelling."
                            ),
                            "fix": "Update Aadhaar or PAN spelling first so both match character-for-character.",
                        }
                    )
                else:
                    issues.append(
                        {
                            "severity": "high",
                            "title": "Major Name Mismatch",
                            "detail": f"'{name_doc1.strip()}' and '{name_doc2.strip()}' differ significantly.",
                            "fix": "Update one document or obtain a Gazette Notification / Marriage Certificate (if post-marriage).",
                        }
                    )

    norm_d1, full1 = _normalize_dob(dob_doc1)
    norm_d2, full2 = _normalize_dob(dob_doc2)

    if norm_d1 and norm_d2:
        if (not full1 or not full2) and norm_d1[:4] == norm_d2[:4]:
            issues.append(
                {
                    "severity": "high",
                    "title": "Year-Only DOB Detected",
                    "detail": "One document only has Birth Year (YYYY) instead of full DD/MM/YYYY.",
                    "fix": "Passport Seva, Sarathi DL, and PAN require full DD/MM/YYYY DOB. Update Aadhaar DOB at an Aadhaar Seva Kendra using Birth Certificate / 10th Marksheet.",
                }
            )
        elif norm_d1 != norm_d2:
            issues.append(
                {
                    "severity": "high",
                    "title": "Date of Birth Mismatch",
                    "detail": f"DOB '{dob_doc1.strip()}' does not match '{dob_doc2.strip()}'.",
                    "fix": "Align DOB across Aadhaar, PAN, and 10th/Birth Certificate before applying—mismatches block Aadhaar-PAN linking and Passport verification.",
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
            "No documents are needed solely for mobile linking—only your biometric verification and ₹50 fee.",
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
                "fee_inr": 50,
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
                "fee_inr": 1500,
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
                "fee_inr": 50,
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
                "fee_inr": 1500,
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
                "fee_inr": 1000,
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
                "fee_inr": 50,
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
                "fee_inr": 1500,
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
                "fee_inr": 1500,
                "done_if": (),
                "requires": (),
                "note": "Citizens aged 50+ automatically qualify for Non-ECR even without a Class 10th certificate.",
            },
            {
                "day": "Day 5",
                "owner": "Applicant",
                "title": "Aadhaar Mobile/Biometric Sync + Senior/Ayushman Benefits",
                "portal": "appointments.uidai.gov.in",
                "fee_inr": 50,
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
) -> dict[str, Any]:
    """Compute a multi-person, dependency-aware timeline and ₹ budget for an Indian life event."""
    event = LIFE_EVENTS[event_id]
    roadmap_steps: list[dict[str, Any]] = []
    total_fee = 0
    ready_now = 0

    for item in event["milestones"]:
        done_if = item["done_if"]
        requires = item["requires"]
        is_done = bool(done_if) and any(asset in owned_assets for asset in done_if)
        missing_reqs = [HOUSEHOLD_ASSETS.get(req, req) for req in requires if req not in owned_assets]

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

        total_fee += fee
        roadmap_steps.append(
            {
                "day": item["day"],
                "owner": item["owner"],
                "title": item["title"],
                "portal": item["portal"],
                "fee_inr": fee,
                "status": status,
                "missing_reqs": missing_reqs,
                "note": item["note"],
            }
        )

    return {
        "event_title": event["title"],
        "summary": event["summary"],
        "steps": roadmap_steps,
        "total_fee_inr": total_fee,
        "ready_now": ready_now,
        "state_overlay": get_state_overlay(state),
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
    "driving_license": {"name": "Driving Licence (Sarathi)", "url": "https://sarathi.parivahan.gov.in", "max_official_fee": 700},
    "passport": {"name": "Indian Passport (PSK)", "url": "https://www.passportindia.gov.in", "max_official_fee": 3500},
    "pan_card": {"name": "PAN Card / Instant e-PAN", "url": "https://www.incometax.gov.in", "max_official_fee": 110},
    "voter_id": {"name": "Voter ID (Form 6 / Form 8)", "url": "https://voters.eci.gov.in", "max_official_fee": 0},
    "aadhaar": {"name": "Aadhaar (UIDAI)", "url": "https://myaadhaar.uidai.gov.in", "max_official_fee": 100},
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
                    f"Phishing / Lookalike domain detected: `{host}` is NOT an official `.gov.in` / `.nic.in` government portal."
                )
            else:
                if risk == "safe":
                    risk = "caution"
                findings.append(
                    f"Unofficial domain `{host}`: private/third-party sites are not official Indian government portals."
                )

    lower_text = text.lower()
    if any(trig in lower_text for trig in SCAM_SMS_TRIGGERS):
        risk = "scam"
        findings.append("Message uses common cyber-scam urgency/APK triggers (e.g., `.apk` file, blocked KYC, or urgent challan payment).")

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
                f"Fee Overcharge Alert: ₹{detected_fee} quoted for {recommended['name']}, whereas official government portal fee is ₹0–₹{max_official}."
            )

    if not domains and not findings:
        if official_hits:
            risk = "safe"
        elif detected_fee is not None and recommended:
            findings.append(f"Quoted ₹{detected_fee} is within official fee limits (up to ₹{recommended['max_official_fee']}).")
        else:
            risk = "caution"
            findings.append("No URL or fee amount found—paste a link, SMS, or ₹ amount to verify.")

    if official_hits and not suspicious_hits and risk == "safe":
        findings.append(f"Verified official government/authorized domain: `{', '.join(official_hits)}`.")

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
