"""Multi-turn dialogue tests against the real nlu.nlu and backend.service modules.

"Today" is fixed to 2026-12-08 (injected into the manager) so eligibility results
(late filing etc.) never change with the real date.
"""
from datetime import date

import pytest

from dialogue.manager import DialogueManager
from dialogue.state import (STAGE_CHECKLIST, STAGE_COLLECTING, STAGE_READY,
                            STAGE_REJECTED, STAGE_START)

TODAY = date(2026, 12, 8)


@pytest.fixture
def bot():
    return DialogueManager(today=TODAY)


def say(bot, *messages):
    reply = ""
    for m in messages:
        reply = bot.handle(m)
    return reply


# ---------------------------------------------------------------- UC1 happy path
def test_uc1_happy_path_single_message(bot):
    r = say(bot, "I want to file an accident claim on MT-2001, it happened on 2026-12-05")
    assert "Eligible under rule R-MTR-01" in r
    assert "FIR copy" in r and "Claim form" in r
    assert bot.state.stage == STAGE_CHECKLIST
    assert bot.state.slots == {"policy_id": "MT-2001", "claim_type": "accident",
                               "incident_date": "2026-12-05"}


def test_uc1_documents_complete_the_claim(bot):
    say(bot, "accident claim on MT-2001 on 2026-12-05")
    say(bot, "I have the claim form, id proof, FIR copy and driving licence")
    assert bot.state.stage == STAGE_CHECKLIST
    r = say(bot, "I also have the RC copy, repair estimate and accident photos")
    assert bot.state.stage == STAGE_READY
    assert bot.state.missing_docs == []
    assert "Ready to submit" in r


# ------------------------------------------------------ UC2 missing information
def test_uc2_asks_one_missing_slot_at_a_time_and_keeps_answers(bot):
    r = say(bot, "I want to file a claim")
    assert "policy ID" in r
    r = say(bot, "HP-1001")
    assert "claim" in r.lower() and "hospitalization" in r      # lists covered claims
    assert bot.state.slots["policy_id"] == "HP-1001"
    r = say(bot, "hospitalization")
    assert "When did the incident happen" in r
    assert bot.state.stage == STAGE_COLLECTING
    r = say(bot, "2026-12-01")
    assert bot.state.stage == STAGE_CHECKLIST
    assert "Discharge summary" in r


def test_uc2_partial_info_in_first_message(bot):
    r = say(bot, "my policy is HM-3001 and there was a flood")
    assert "When did the incident happen" in r
    assert bot.state.slots["policy_id"] == "HM-3001"
    assert bot.state.slots["claim_type"] == "flood"


def test_relative_date_yesterday(bot):
    say(bot, "MT-2001 accident")
    say(bot, "yesterday")
    assert bot.state.slots["incident_date"] == "2026-12-07"
    assert bot.state.stage == STAGE_CHECKLIST


# ------------------------------------------------------------- UC3 corrections
def test_uc3_correct_claim_type_keeps_other_slots_and_regenerates_checklist(bot):
    say(bot, "accident claim on MT-2001 on 2026-12-06")
    say(bot, "I have the FIR copy")
    r = say(bot, "actually it was theft")
    assert bot.state.slots == {"policy_id": "MT-2001", "claim_type": "theft",
                               "incident_date": "2026-12-06"}
    assert "Updated claim type from accident to theft" in r
    assert "Non-traceable certificate" in r and "Driving licence" not in r
    assert bot.state.checklist == ["Claim form", "Policyholder ID proof", "FIR copy",
                                   "Vehicle RC copy", "All vehicle keys",
                                   "Non-traceable certificate"]
    assert "FIR copy" in bot.state.docs_have          # documents the user has are kept
    assert "FIR copy" not in bot.state.missing_docs


def test_uc3_correct_date_regenerates_eligibility(bot):
    r = say(bot, "accident claim on MT-2001 on 2026-12-06")
    assert bot.state.eligibility["late"] is False
    r = say(bot, "sorry, the date was 2026-11-28")        # 10 days ago, limit is 7
    assert bot.state.slots["incident_date"] == "2026-11-28"
    assert bot.state.slots["claim_type"] == "accident"
    assert "Updated incident date from 2026-12-06 to 2026-11-28" in r
    assert bot.state.eligibility["late"] is True
    assert "manual review" in r


def test_uc3_correct_policy(bot):
    say(bot, "hospitalization claim on HP-1001 on 2026-12-01")
    r = say(bot, "no, my policy is HP-1002")
    assert bot.state.slots["policy_id"] == "HP-1002"
    assert bot.state.slots["claim_type"] == "hospitalization"
    assert "Updated policy ID from HP-1001 to HP-1002" in r


# ------------------------------------------------------- UC4/UC5 style outcomes
def test_expired_policy_is_rejected_and_only_policy_is_cleared(bot):
    r = say(bot, "hospitalization claim on HP-1003 on 2026-12-01")
    assert "expired" in r
    assert bot.state.stage == STAGE_REJECTED
    assert bot.state.slots["policy_id"] is None
    assert bot.state.slots["claim_type"] == "hospitalization"
    assert bot.state.slots["incident_date"] == "2026-12-01"
    r = say(bot, "HP-1001")
    assert bot.state.stage == STAGE_CHECKLIST         # resumes without re-asking the rest


def test_claim_type_not_covered_by_policy(bot):
    r = say(bot, "maternity claim on HP-1002 on 2026-12-01")
    assert "does not cover" in r
    assert bot.state.slots["policy_id"] == "HP-1002"
    assert bot.state.slots["claim_type"] is None
    say(bot, "hospitalization")
    assert bot.state.stage == STAGE_CHECKLIST


def test_late_filing_is_flagged_for_manual_review(bot):
    r = say(bot, "baggage loss claim on TR-4004 on 2026-09-01")
    assert "Late filing" in r and "manual review" in r
    assert bot.state.eligibility["late"] and bot.state.eligibility["needs_review"]
    assert bot.state.checklist                          # checklist is still produced


def test_incident_outside_policy_period(bot):
    r = say(bot, "accident claim on MT-2001 on 2026-01-10")
    assert "outside the policy period" in r
    assert bot.state.slots["incident_date"] is None
    assert bot.state.slots["policy_id"] == "MT-2001"


def test_uncovered_claim_type_caught_before_date_is_given(bot):
    say(bot, "HP-1002")
    r = say(bot, "maternity")
    assert "does not cover" in r and "When did" not in r.split("covers:")[0]
    assert bot.state.slots["claim_type"] is None
    assert bot.state.slots["policy_id"] == "HP-1002"
    r = say(bot, "hospitalization")
    assert "When did the incident happen" in r


def test_expired_policy_caught_immediately(bot):
    r = say(bot, "HP-1003")
    assert "expired" in r
    assert bot.state.slots["policy_id"] is None
    assert "policy ID" in r


def test_plain_file_a_claim_prompts_without_saying_not_understood(bot):
    r = say(bot, "I want to file a claim")
    assert "didn't understand" not in r and "policy ID" in r


# ----------------------------------------------------------- errors / fallbacks
def test_unknown_policy_id_keeps_other_slots(bot):
    r = say(bot, "theft claim for HP-9999")
    assert "not found" in r
    assert bot.state.slots["policy_id"] is None
    assert bot.state.slots["claim_type"] == "theft"
    assert "policy ID" in r                             # asks again


def test_bad_policy_in_correction_keeps_old_valid_policy(bot):
    say(bot, "accident claim on MT-2001 on 2026-12-06")
    r = say(bot, "actually it is MT-9999")
    assert bot.state.slots["policy_id"] == "MT-2001"
    assert bot.state.stage == STAGE_CHECKLIST
    assert "not found" in r


def test_future_date_rejected(bot):
    say(bot, "accident claim on MT-2001")
    r = say(bot, "2099-01-01")
    assert "future" in r
    assert bot.state.slots["incident_date"] is None


def test_gibberish_does_not_lose_state(bot):
    say(bot, "MT-2001")
    before = dict(bot.state.slots)
    r = say(bot, "blah blah banana")
    assert "didn't understand" in r
    assert bot.state.slots == before


def test_help_greeting_and_reset(bot):
    assert "insurance claim" in say(bot, "help").lower()
    assert "Hello" in say(bot, "hi")
    say(bot, "MT-2001 accident")
    r = say(bot, "start over")
    assert "policy ID" in r
    assert bot.state.slots == {"policy_id": None, "claim_type": None, "incident_date": None}
    assert bot.state.stage == STAGE_START


def test_claim_status_is_out_of_scope(bot):
    r = say(bot, "where is my claim")
    assert "can't track" in r


def test_have_everything_shortcut(bot):
    say(bot, "accident claim on MT-2001 on 2026-12-06")
    r = say(bot, "I have all the documents")
    assert bot.state.stage == STAGE_READY and "Ready to submit" in r


def test_snapshot_for_ui(bot):
    say(bot, "accident claim on MT-2001 on 2026-12-06")
    snap = bot.state.snapshot()
    assert snap["stage"] == STAGE_CHECKLIST and snap["turns"] == 1
    assert snap["missing_docs"] and snap["eligibility"]["ok"]


# ------------------------------------------------- known NLU limitations (Person 2)
@pytest.mark.xfail(reason="NLU negation misses 'don't have the FIR copy' (article 'the')", strict=True)
def test_negated_document_with_article(bot):
    say(bot, "accident claim on MT-2001 on 2026-12-06")
    say(bot, "I don't have the FIR copy")
    assert "FIR copy" not in bot.state.docs_have
