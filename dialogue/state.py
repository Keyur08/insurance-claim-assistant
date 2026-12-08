"""Conversation state for the Insurance Claim Checklist Assistant (Person 3)."""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# Order in which missing slots are asked for.
SLOT_ORDER = ["policy_id", "claim_type", "incident_date"]

SLOT_LABELS = {
    "policy_id": "policy ID",
    "claim_type": "claim type",
    "incident_date": "incident date",
}

# Conversation stages (shown in the Streamlit sidebar by Person 4).
STAGE_START = "start"            # nothing collected yet
STAGE_COLLECTING = "collecting"  # asking for missing slots
STAGE_REJECTED = "rejected"      # last eligibility check failed
STAGE_CHECKLIST = "checklist"    # eligible; checklist shown, documents outstanding
STAGE_READY = "ready"            # eligible and every document is in


@dataclass
class ConversationState:
    slots: Dict[str, Optional[str]] = field(
        default_factory=lambda: {s: None for s in SLOT_ORDER}
    )
    docs_have: List[str] = field(default_factory=list)  # canonical names from NLU
    stage: str = STAGE_START
    policy: Optional[dict] = None          # backend policy record for slots["policy_id"]
    eligibility: Optional[dict] = None     # last check_eligibility() result
    checklist: List[str] = field(default_factory=list)
    missing_docs: List[str] = field(default_factory=list)
    last_asked: Optional[str] = None       # slot we most recently asked for
    history: List[dict] = field(default_factory=list)  # {"role", "text", "intent"}

    @property
    def missing_slots(self) -> List[str]:
        return [s for s in SLOT_ORDER if not self.slots.get(s)]

    @property
    def slots_complete(self) -> bool:
        return not self.missing_slots

    def log(self, role: str, text: str, intent: Optional[str] = None) -> None:
        self.history.append({"role": role, "text": text, "intent": intent})

    def snapshot(self) -> Dict[str, Any]:
        """Plain-dict view for the UI sidebar and the evaluation script."""
        return {
            "stage": self.stage,
            "slots": dict(self.slots),
            "missing_slots": self.missing_slots,
            "docs_have": list(self.docs_have),
            "checklist": list(self.checklist),
            "missing_docs": list(self.missing_docs),
            "eligibility": dict(self.eligibility) if self.eligibility else None,
            "turns": sum(1 for h in self.history if h["role"] == "user"),
        }
