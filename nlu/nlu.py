"""
NLU module for Insurance Claim Checklist Assistant
Project #23 - Person 2: Natural Language Understanding

Public interface:
    parse(text) -> {"intent": str, "slots": {...}}
    validate(slot, value) -> (ok: bool, error_msg: str)

This module is deliberately independent of backend.service and uses only
the Python standard library. Policy IDs and document names are based on the
synthetic coursework data supplied with the project.
"""

import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Project vocabulary
# ---------------------------------------------------------------------------

CLAIM_TYPES = {
    "hospitalization",
    "day_care",
    "maternity",
    "accident",
    "theft",
    "windshield",
    "fire",
    "flood",
    "burglary",
    "baggage_loss",
    "medical_emergency",
    "trip_cancellation",
}

POLICY_IDS = {
    "HP-1001", "HP-1002", "HP-1003",
    "MT-2001", "MT-2002", "MT-2003",
    "HM-3001", "HM-3002",
    "TR-4004", "TR-4005",
}

# Canonical document names from claim_rules.json, including common documents.
DOCUMENT_NAMES = [
    "Claim form",
    "Policyholder ID proof",
    "Discharge summary",
    "Hospital bills",
    "Prescriptions",
    "Cancelled cheque",
    "Day-care certificate",
    "Birth certificate",
    "FIR copy",
    "Driving licence",
    "Vehicle RC copy",
    "Repair estimate",
    "Accident photos",
    "All vehicle keys",
    "Non-traceable certificate",
    "Damage photos",
    "Repair invoice",
    "Fire brigade report",
    "List of damaged items",
    "Property ownership proof",
    "List of stolen items",
    "Purchase bills of stolen items",
    "Property Irregularity Report (PIR)",
    "Boarding pass",
    "Passport copy",
    "List of lost items",
    "Medical reports",
    "Booking confirmation",
    "Cancellation proof",
    "Reason proof (medical certificate etc.)",
]

# Each alias maps to the exact canonical claim_type key used by the backend.
CLAIM_ALIASES = {
    "hospitalization": [
        "hospitalization", "hospitalisation", "hospital admission",
        "hospital stay", "inpatient", "admitted to hospital",
    ],
    "day_care": [
        "day_care", "day care", "day-care", "daycare",
        "day care procedure", "same day procedure",
    ],
    "maternity": ["maternity", "pregnancy", "childbirth", "delivery"],
    "accident": [
        "accident", "car accident", "vehicle accident", "collision",
        "crash", "accidental damage",
    ],
    "theft": ["theft", "stolen vehicle", "car stolen", "vehicle stolen"],
    "windshield": [
        "windshield", "windscreen", "car glass", "window glass",
        "windshield damage", "windscreen damage",
    ],
    "fire": ["fire", "fire damage", "house fire"],
    "flood": ["flood", "flooding", "water damage from flood"],
    "burglary": ["burglary", "break-in", "break in", "house break-in"],
    "baggage_loss": [
        "baggage_loss", "baggage loss", "lost baggage", "lost luggage",
        "missing luggage", "luggage loss",
    ],
    "medical_emergency": [
        "medical_emergency", "medical emergency", "emergency treatment",
        "medical treatment abroad", "hospital emergency abroad",
    ],
    "trip_cancellation": [
        "trip_cancellation", "trip cancellation", "cancelled trip",
        "canceled trip", "cancel my trip", "travel cancellation",
    ],
}

# Aliases map natural user wording to the canonical document names above.
DOCUMENT_ALIASES = {
    "Claim form": ["claim form", "claim application form"],
    "Policyholder ID proof": [
        "policyholder id proof", "id proof", "identity proof",
        "identity document", "policyholder identification",
    ],
    "Discharge summary": ["discharge summary", "hospital discharge papers"],
    "Hospital bills": ["hospital bills", "hospital bill", "medical bills"],
    "Prescriptions": ["prescriptions", "prescription", "doctor prescriptions"],
    "Cancelled cheque": ["cancelled cheque", "canceled cheque", "void cheque"],
    "Day-care certificate": ["day-care certificate", "day care certificate"],
    "Birth certificate": ["birth certificate"],
    "FIR copy": ["fir copy", "fir", "police report"],
    "Driving licence": [
        "driving licence", "driving license", "driver's license",
        "drivers license",
    ],
    "Vehicle RC copy": [
        "vehicle rc copy", "rc copy", "registration certificate",
        "vehicle registration",
    ],
    "Repair estimate": ["repair estimate", "garage estimate"],
    "Accident photos": ["accident photos", "photos of accident"],
    "All vehicle keys": ["all vehicle keys", "all car keys", "spare keys and car keys"],
    "Non-traceable certificate": [
        "non-traceable certificate", "non traceable certificate",
    ],
    "Damage photos": ["damage photos", "photos of damage", "damage pictures"],
    "Repair invoice": ["repair invoice", "garage invoice"],
    "Fire brigade report": ["fire brigade report", "fire department report"],
    "List of damaged items": ["list of damaged items", "damaged items list"],
    "Property ownership proof": [
        "property ownership proof", "proof of property ownership",
        "ownership documents",
    ],
    "List of stolen items": ["list of stolen items", "stolen items list"],
    "Purchase bills of stolen items": [
        "purchase bills of stolen items", "bills for stolen items",
        "purchase receipts for stolen items",
    ],
    "Property Irregularity Report (PIR)": [
        "property irregularity report", "pir", "baggage irregularity report",
    ],
    "Boarding pass": ["boarding pass", "boarding passes"],
    "Passport copy": ["passport copy", "passport"],
    "List of lost items": ["list of lost items", "lost items list"],
    "Medical reports": ["medical reports", "medical report", "doctor's report"],
    "Booking confirmation": ["booking confirmation", "flight booking confirmation"],
    "Cancellation proof": ["cancellation proof", "proof of cancellation"],
    "Reason proof (medical certificate etc.)": [
        "reason proof", "medical certificate", "proof of reason",
    ],
}


# ---------------------------------------------------------------------------
# Text and date helpers
# ---------------------------------------------------------------------------

def _clean_text(value: Any) -> str:
    """Return a safe, lowercase, whitespace-normalized string."""
    if value is None:
        return ""
    return " ".join(str(value).strip().lower().split())


def _contains_phrase(text: str, phrase: str) -> bool:
    """Match a phrase without matching it as part of a larger word."""
    phrase = _clean_text(phrase)
    if not phrase:
        return False
    pattern = r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def _parse_date(value: Any) -> Optional[date]:
    """
    Parse common date formats into datetime.date.
    Numeric slash/dash dates are interpreted day-first (DD/MM/YYYY).
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None

    raw = value.strip()
    if not raw:
        return None

    formats = (
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%d %B %Y",
        "%d %b %Y",
        "%B %d, %Y",
        "%b %d, %Y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _extract_incident_date(text: str) -> Optional[str]:
    """Find a recognizable date and return it in ISO YYYY-MM-DD format."""
    # ISO date
    patterns = [
        r"\b\d{4}-\d{1,2}-\d{1,2}\b",
        r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b",
        r"\b\d{1,2}\.\d{1,2}\.\d{4}\b",
        r"\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+\d{4}\b",
        r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+\d{1,2},?\s+\d{4}\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            parsed = _parse_date(match.group(0))
            if parsed:
                return parsed.isoformat()
    return None


def _is_negated_document(text: str, start: int) -> bool:
    """Check whether a document mention is preceded by a simple negation."""
    prefix = text[max(0, start - 45):start]
    negation_patterns = (
        r"\b(?:do not|don't|dont|did not|didn't|haven't|have not|hasn't|has not)\s+(?:got\s+)?(?:have\s+)?$",
        r"\bno\s+$",
        r"\bmissing\s+$",
        r"\bwithout\s+$",
    )
    return any(re.search(p, prefix, flags=re.IGNORECASE) for p in negation_patterns)


def _extract_documents(text: str) -> List[str]:
    """Extract documents the user says they have, using canonical names."""
    found: List[str] = []
    lowered = _clean_text(text)

    for canonical, aliases in DOCUMENT_ALIASES.items():
        for alias in sorted(aliases, key=len, reverse=True):
            pattern = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
            match = re.search(pattern, lowered, flags=re.IGNORECASE)
            if match and not _is_negated_document(lowered, match.start()):
                found.append(canonical)
                break

    # Preserve the canonical document ordering and avoid duplicates.
    return [name for name in DOCUMENT_NAMES if name in set(found)]


def _extract_claim_type(text: str) -> Optional[str]:
    """Extract the most specific claim type mentioned in the text."""
    lowered = _clean_text(text)
    matches = []

    for claim_type, aliases in CLAIM_ALIASES.items():
        for alias in aliases:
            if _contains_phrase(lowered, alias):
                matches.append((len(alias), claim_type))
    if not matches:
        return None

    # Prefer the longest phrase; stable ordering resolves equal-length matches.
    matches.sort(key=lambda item: item[0], reverse=True)
    return matches[0][1]


def _extract_policy_id(text: str) -> Optional[str]:
    match = re.search(r"\b(?:HP|MT|HM|TR)\s*-\s*\d{4}\b", text, flags=re.IGNORECASE)
    if not match:
        return None
    return re.sub(r"\s+", "", match.group(0)).upper()


# ---------------------------------------------------------------------------
# Public NLU functions
# ---------------------------------------------------------------------------

def parse(text: str) -> Dict[str, Any]:
    """
    Parse a user message into an intent and slots.

    Returned slot names follow the project specification:
        policy_id, claim_type, incident_date, docs_have
    """
    if not isinstance(text, str):
        text = ""

    original = text.strip()
    lowered = _clean_text(original)

    slots = {
        "policy_id": _extract_policy_id(original),
        "claim_type": _extract_claim_type(lowered),
        "incident_date": _extract_incident_date(original),
        "docs_have": _extract_documents(lowered),
    }

    # Basic intent classification. DialogueManager can use the extracted
    # slots to decide which missing information to ask the user for next.
    if not lowered:
        intent = "unknown"
    elif re.fullmatch(r"(hi|hello|hey|good morning|good afternoon|good evening)[!. ]*", lowered):
        intent = "greeting"
    elif any(term in lowered for term in (
        "check claim status", "claim status", "track my claim",
        "status of my claim", "where is my claim",
    )):
        intent = "check_claim_status"
    elif slots["docs_have"] and not slots["claim_type"] and not slots["policy_id"]:
        intent = "provide_documents"
    elif (
        slots["policy_id"]
        or slots["claim_type"]
        or slots["incident_date"]
        or any(term in lowered for term in (
            "file a claim", "file claim", "make a claim", "submit a claim",
            "insurance claim", "claim for",
        ))
    ):
        intent = "file_claim"
    else:
        intent = "unknown"

    return {"intent": intent, "slots": slots}


def validate(slot: str, value: Any) -> Tuple[bool, str]:
    """
    Validate one extracted slot.

    Returns:
        (True, "") when valid
        (False, explanation) when invalid

    Note: claim_type validation checks the project-wide vocabulary. Whether
    a particular policy covers that claim is checked by backend.service.
    """
    if not isinstance(slot, str):
        return False, "Slot name must be a string."

    slot = slot.strip().lower()

    if slot == "policy_id":
        if value is None or not str(value).strip():
            return False, "Please provide your policy ID."
        normalized = re.sub(r"\s+", "", str(value)).upper()
        if not re.fullmatch(r"(HP|MT|HM|TR)-\d{4}", normalized):
            return False, "Policy ID must look like HP-1001, MT-2001, HM-3001 or TR-4004."
        if normalized not in POLICY_IDS:
            return False, f"Policy ID '{normalized}' was not found in the sample policy data."
        return True, ""

    if slot == "claim_type":
        if value is None or not str(value).strip():
            return False, "Please specify the type of claim."
        normalized = _clean_text(value)
        extracted = _extract_claim_type(normalized)
        if extracted is None:
            allowed = ", ".join(sorted(CLAIM_TYPES))
            return False, f"Unknown claim type. Supported claim types are: {allowed}."
        return True, ""

    if slot == "incident_date":
        if value is None or not str(value).strip():
            return False, "Please provide the date of the incident."
        parsed = _parse_date(value)
        if parsed is None:
            return False, "Date must be recognizable, for example 2026-11-28 or 28/11/2026."
        if parsed > date.today():
            return False, "Incident date cannot be in the future."
        return True, ""

    if slot == "docs_have":
        if value is None:
            return True, ""
        if not isinstance(value, (list, tuple, set)):
            return False, "Documents provided must be a list of document names."
        unknown = [
            str(item) for item in value
            if not any(_contains_phrase(_clean_text(item), alias)
                       for aliases in DOCUMENT_ALIASES.values()
                       for alias in aliases)
        ]
        if unknown:
            return False, "Unrecognized document name(s): " + ", ".join(unknown)
        return True, ""

    return False, f"Unknown slot '{slot}'."
