"""Dialogue manager: NLU -> validate -> update state -> ask next slot -> backend -> reply.

Interfaces used (as documented in the README):
  nlu.nlu.parse(text)            -> {"intent", "slots": {policy_id, claim_type, incident_date, docs_have}}
  nlu.nlu.validate(slot, value)  -> (ok, error_msg)
  backend.service.get_policy / build_checklist / check_eligibility / find_missing / summarize_claim

Design rules
  * A slot is only changed when the user provides a *new, valid* value for it.
  * A correction ("actually it was theft") changes only that slot; everything else is
    kept and the eligibility result + checklist are regenerated.
  * Documents the user already has are kept across corrections, so only the
    missing-document list is recomputed.
  * Errors (unknown policy, wrong claim type for the policy, bad date, gibberish)
    never wipe valid state; the bot explains the problem and asks again.
"""
import re
from datetime import date
from typing import List, Optional

from backend import service as backend_service
from dialogue.dates import parse_relative_date
from dialogue.state import (
    SLOT_LABELS, SLOT_ORDER, ConversationState,
    STAGE_CHECKLIST, STAGE_COLLECTING, STAGE_READY, STAGE_REJECTED, STAGE_START,
)
from nlu import nlu as nlu_module

CLAIM_LABELS = {
    "hospitalization": "hospitalization", "day_care": "day-care procedure",
    "maternity": "maternity", "accident": "accident", "theft": "theft",
    "windshield": "windshield damage", "fire": "fire", "flood": "flood",
    "burglary": "burglary", "baggage_loss": "baggage loss",
    "medical_emergency": "medical emergency", "trip_cancellation": "trip cancellation",
}

HELP_TEXT = (
    "I help you file an insurance claim. Tell me your policy ID (e.g. HP-1001), the "
    "claim type (e.g. accident, theft, fire, hospitalization, baggage loss) and the "
    "incident date (e.g. 2026-12-05 or 'yesterday'). I'll check eligibility, give you "
    "the document checklist and tell you what is still missing. You can correct any "
    "detail at any time, e.g. 'actually it was theft', or say 'start over'."
)

_CORRECTION_CUES = re.compile(
    r"\b(actually|sorry|no[, ]|not that|wrong|instead|change|correct|i meant|my mistake|oops)\b", re.I)
_HELP_CUES = re.compile(r"\b(help|what can you do|how does this work|how do i)\b", re.I)
_RESET_CUES = re.compile(r"\b(start over|start again|new claim|another claim|reset|restart)\b", re.I)
_ALL_DOCS = re.compile(r"\b(all of (them|these|it)|everything|all (the )?(documents|docs)|i have all)\b", re.I)
_NO_DOCS = re.compile(r"^(none|nothing|no|nope|not yet|none yet)[.! ]*$", re.I)


def _slot_text(slot: str, value: str) -> str:
    return CLAIM_LABELS.get(value, value) if slot == "claim_type" else value


class DialogueManager:
    def __init__(self, nlu=nlu_module, backend=backend_service, today: Optional[date] = None):
        self.nlu = nlu
        self.backend = backend
        self._today = today          # injectable "today" so tests are deterministic
        self.state = ConversationState()

    # ------------------------------------------------------------------ API
    @property
    def today(self) -> date:
        return self._today or date.today()

    def reset(self) -> None:
        self.state = ConversationState()

    def handle(self, user_text: str) -> str:
        """Process one user turn and return the bot's reply."""
        text = (user_text or "").strip()
        parsed = self.nlu.parse(text)
        self.state.log("user", text, parsed["intent"])
        reply = self._respond(text, parsed)
        self.state.log("bot", reply)
        return reply

    # -------------------------------------------------------------- routing
    def _respond(self, text: str, parsed: dict) -> str:
        st = self.state
        intent, slots = parsed["intent"], parsed["slots"]

        if _RESET_CUES.search(text):
            self.reset()
            return "Okay, let's start a new claim. " + self._prompt_for("policy_id")

        if intent == "greeting":
            return "Hello! I can help you file an insurance claim. " + self._next_step_prompt()

        if intent == "check_claim_status":
            return ("I can't track existing claims, but I can help you file a new one and "
                    "prepare its document checklist. " + self._next_step_prompt())

        if _HELP_CUES.search(text) and not any(slots[k] for k in SLOT_ORDER):
            return HELP_TEXT + " " + self._next_step_prompt()

        # Relative dates ("yesterday") are not covered by the NLU; add them here.
        if not slots.get("incident_date"):
            rel = parse_relative_date(text, self.today)
            if rel:
                slots = {**slots, "incident_date": rel}

        notes, errors = self._apply_slots(text, slots)
        doc_notes = self._apply_documents(text, slots.get("docs_have") or [])

        provided_something = any(slots.get(k) for k in SLOT_ORDER) or bool(slots.get("docs_have"))
        if intent == "unknown" and not (provided_something or notes or errors or doc_notes):
            return self._fallback()

        return self._compose(notes + errors + doc_notes, errors=bool(errors))

    # ---------------------------------------------------------------- slots
    def _apply_slots(self, text: str, slots: dict):
        """Validate and store new slot values. Returns (notes, errors)."""
        st = self.state
        notes: List[str] = []
        errors: List[str] = []
        is_correction_msg = bool(_CORRECTION_CUES.search(text))

        for name in SLOT_ORDER:
            value = slots.get(name)
            if not value:
                continue
            ok, err = self.nlu.validate(name, value)
            if not ok:
                errors.append(err)
                continue
            old = st.slots[name]
            if old == value:
                continue
            if old:
                notes.append(
                    f"Updated {SLOT_LABELS[name]} from {_slot_text(name, old)} to "
                    f"{_slot_text(name, value)}."
                )
            elif is_correction_msg and st.stage in (STAGE_REJECTED, STAGE_CHECKLIST, STAGE_READY):
                notes.append(f"Got it, {SLOT_LABELS[name]}: {_slot_text(name, value)}.")
            st.slots[name] = value
            if name == "policy_id":
                st.policy = self.backend.get_policy(value)
        return notes, errors

    # ------------------------------------------------------------ documents
    def _apply_documents(self, text: str, docs: List[str]) -> List[str]:
        st = self.state
        notes: List[str] = []
        awaiting_docs = st.stage in (STAGE_CHECKLIST, STAGE_READY)

        if awaiting_docs and st.checklist and _ALL_DOCS.search(text) and not docs:
            docs = list(st.checklist)
        if awaiting_docs and _NO_DOCS.match(text):
            return ["No problem, you can send them whenever you have them."]

        new = [d for d in docs if d not in st.docs_have]
        if new:
            st.docs_have.extend(new)
            notes.append("Noted: " + ", ".join(new) + ".")
        return notes

    # -------------------------------------------------------------- compose
    def _compose(self, notes: List[str], errors: bool = False) -> str:
        st = self.state
        parts = list(notes)

        if not st.slots_complete:
            parts += self._early_checks()
            st.stage = STAGE_COLLECTING if any(st.slots.values()) else STAGE_START
            parts.append(self._prompt_for(st.missing_slots[0]))
            return " ".join(parts)

        # All three slots known: eligibility + checklist (always regenerated, so a
        # correction can never leave a stale checklist behind).
        result = self.backend.check_eligibility(
            st.policy, st.slots["claim_type"], st.slots["incident_date"],
            as_of=self.today,
        )
        st.eligibility = result
        if not result["ok"]:
            return " ".join(parts + self._reject(result))

        try:
            st.checklist = self.backend.build_checklist(
                st.policy["policy_type"], st.slots["claim_type"])
        except ValueError as exc:
            st.stage = STAGE_REJECTED
            st.checklist, st.missing_docs = [], []
            return " ".join(parts + [f"Sorry, I can't build a checklist for that claim ({exc})."])

        summary = self.backend.summarize_claim(st.checklist, st.docs_have)
        st.missing_docs = summary["missing"]
        parts.append(self._checklist_message(result, summary))
        st.stage = STAGE_READY if not summary["missing"] else STAGE_CHECKLIST
        return " ".join(parts)

    def _checklist_message(self, result: dict, summary: dict) -> str:
        st = self.state
        claim = CLAIM_LABELS.get(st.slots["claim_type"], st.slots["claim_type"])
        lines = [f"{result['reason']}"]
        lines.append(f"Document checklist for your {claim} claim ({st.slots['policy_id']}):")
        for doc in st.checklist:
            lines.append(f"  [{'x' if doc in summary['ready_docs'] else ' '}] {doc}")
        if summary["missing"]:
            lines.append(
                f"{summary['ready']} of {summary['total']} ready. Still missing: "
                + ", ".join(summary["missing"]) + ". Tell me which documents you have."
            )
        else:
            lines.append(f"All {summary['total']} documents are ready. {summary['status']}!")
        return "\n".join(lines)

    # ---------------------------------------------------------- rejections
    def _early_checks(self) -> List[str]:
        """Catch obvious problems as soon as the policy is known, before every slot is filled."""
        st = self.state
        policy = st.policy
        if not policy:
            return []
        if policy["status"] != "active":
            msg = f"Policy {policy['policy_id']} is {policy['status']}, so claims cannot be filed."
            st.slots["policy_id"], st.policy = None, None
            return [f"Sorry, I can't proceed: {msg} If that was the wrong policy, please give another policy ID."]
        claim = st.slots["claim_type"]
        if claim and claim not in policy["covered_claims"]:
            covered = ", ".join(policy["covered_claims"])
            st.slots["claim_type"] = None
            return [f"Sorry, policy {policy['policy_id']} ({policy['policy_type']}) does not cover "
                    f"'{claim}'. It covers: {covered}."]
        return []

    def _reject(self, result: dict) -> List[str]:
        """Eligibility failed: explain, drop only the offending slot, ask for it again."""
        st = self.state
        st.stage = STAGE_REJECTED
        st.checklist, st.missing_docs = [], []
        policy = st.policy or {}
        if policy.get("status") != "active":
            bad = "policy_id"
        elif st.slots["claim_type"] not in policy.get("covered_claims", []):
            bad = "claim_type"
        else:
            bad = "incident_date"
        st.slots[bad] = None
        if bad == "policy_id":
            st.policy = None
        st.last_asked = bad
        hint = {
            "policy_id": "If that was the wrong policy, please give another policy ID.",
            "claim_type": "Please choose one of those claim types, or give a different policy ID.",
            "incident_date": "Please give a date within the policy period.",
        }[bad]
        return [f"Sorry, I can't proceed: {result['reason']}", hint]

    # -------------------------------------------------------------- prompts
    def _prompt_for(self, slot: str) -> str:
        st = self.state
        st.last_asked = slot
        if slot == "policy_id":
            return "What is your policy ID? (for example HP-1001)"
        if slot == "claim_type":
            covered = (st.policy or {}).get("covered_claims")
            if covered:
                opts = ", ".join(CLAIM_LABELS.get(c, c) for c in covered)
                return f"What type of claim is this? Your policy covers: {opts}."
            return "What type of claim is this? (e.g. accident, theft, fire, hospitalization)"
        return "When did the incident happen? (e.g. 2026-12-05, 05/12/2026 or 'yesterday')"

    def _next_step_prompt(self) -> str:
        st = self.state
        if st.stage == STAGE_CHECKLIST and st.missing_docs:
            return "Still missing: " + ", ".join(st.missing_docs) + "."
        if st.stage == STAGE_READY:
            return "Your claim is ready. Say 'new claim' to start another."
        if st.missing_slots:
            return self._prompt_for(st.missing_slots[0])
        return "Tell me which documents you have."

    def _fallback(self) -> str:
        return ("Sorry, I didn't understand that. " + self._next_step_prompt()
                + " (Say 'help' to see what I can do.)")
