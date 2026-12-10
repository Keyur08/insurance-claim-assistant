"""End-to-end tests covering the 5 use cases, 2 negative cases, and the Streamlit UI."""
from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from dialogue.manager import DialogueManager
from dialogue.state import (
    STAGE_CHECKLIST,
    STAGE_COLLECTING,
    STAGE_READY,
    STAGE_REJECTED,
    STAGE_START,
)

TODAY = date(2026, 12, 8)


def run_turns(turns):
    bot = DialogueManager(today=TODAY)
    replies = [bot.handle(msg) for msg in turns]
    return bot, replies


def test_e2e_uc1_complete_motor_claim_to_ready():
    bot, replies = run_turns([
        "I want to file an accident claim on MT-2001, happened on 2026-12-05",
        "I have the claim form, ID proof, FIR copy and driving licence",
        "I also have the RC copy, repair estimate and accident photos",
    ])
    assert "Eligible under rule R-MTR-01" in replies[0]
    assert "3 of 7 ready" not in replies[1] and "4 of 7 ready" in replies[1]
    assert bot.state.stage == STAGE_READY
    assert bot.state.missing_docs == []
    assert "Ready to submit" in replies[-1]


def test_e2e_uc2_missing_slots_collected_across_turns():
    bot, replies = run_turns([
        "I need to submit an insurance claim",
        "HP-1001",
        "day care",
        "yesterday",
    ])
    assert "policy ID" in replies[0]
    assert "hospitalization" in replies[1].lower()
    assert "When did the incident happen" in replies[2]
    assert bot.state.slots == {
        "policy_id": "HP-1001",
        "claim_type": "day_care",
        "incident_date": "2026-12-07",
    }
    assert bot.state.stage == STAGE_CHECKLIST
    assert "Day-care certificate" in replies[3]


def test_e2e_uc3_correction_regenerates_checklist_and_keeps_docs():
    bot, replies = run_turns([
        "accident claim for MT-2002 on 2026-12-06",
        "I have the FIR copy and RC copy",
        "sorry, it was actually theft",
    ])
    assert bot.state.slots == {
        "policy_id": "MT-2002",
        "claim_type": "theft",
        "incident_date": "2026-12-06",
    }
    assert "Updated claim type from accident to theft" in replies[2]
    assert "Non-traceable certificate" in replies[2]
    assert "Repair estimate" not in replies[2]
    assert set(bot.state.docs_have) == {"FIR copy", "Vehicle RC copy"}
    assert "FIR copy" not in bot.state.missing_docs
    assert "Vehicle RC copy" not in bot.state.missing_docs


def test_e2e_uc4_late_filing_flagged_for_manual_review():
    bot, replies = run_turns([
        "baggage loss claim on TR-4004 on 2026-09-01",
        "I have the PIR, boarding pass and passport copy",
    ])
    assert "Late filing" in replies[0] and "manual review" in replies[0]
    assert bot.state.eligibility["late"] is True
    assert bot.state.eligibility["needs_review"] is True
    assert bot.state.stage == STAGE_CHECKLIST
    assert "3 of 6 ready" in replies[1]


def test_e2e_uc5_uncovered_claim_and_expired_policy_recovery():
    bot1, replies1 = run_turns([
        "HM-3002",
        "flood",
        "fire",
        "2026-12-01",
    ])
    assert "does not cover" in replies1[1]
    assert bot1.state.slots["policy_id"] == "HM-3002"
    assert bot1.state.slots["claim_type"] == "fire"
    assert bot1.state.stage == STAGE_CHECKLIST
    assert "Fire brigade report" in replies1[3]

    bot2, replies2 = run_turns([
        "hospitalization on HP-1003 on 2026-12-01",
        "HP-1001",
    ])
    assert "expired" in replies2[0]
    assert bot2.state.stage == STAGE_CHECKLIST
    assert bot2.state.slots["policy_id"] == "HP-1001"


def test_e2e_n1_invalid_policy_future_date_and_gibberish():
    bot, replies = run_turns([
        "theft claim on HP-9999",
        "MT-2001",
        "2099-05-01",
        "blargle fizzbuzz",
        "2026-12-07",
    ])
    assert "not found" in replies[0]
    assert "future" in replies[2]
    assert "didn't understand" in replies[3]
    assert bot.state.slots == {
        "policy_id": "MT-2001",
        "claim_type": "theft",
        "incident_date": "2026-12-07",
    }
    assert bot.state.stage == STAGE_CHECKLIST


def test_e2e_n2_out_of_scope_and_reset():
    bot, replies = run_turns([
        "where is my claim",
        "MT-2001 accident",
        "start over",
    ])
    assert "can't track" in replies[0]
    assert bot.state.stage == STAGE_START
    assert bot.state.slots == {"policy_id": None, "claim_type": None, "incident_date": None}
    assert "new claim" in replies[2].lower()


def test_e2e_streamlit_app_flow_and_reset():
    at = AppTest.from_file("app.py").run()
    assert not at.exception
    assert len(at.chat_message) == 1

    at.chat_input[0].set_value("accident claim on MT-2001 on 2026-12-05").run()
    assert not at.exception
    assert len(at.chat_message) == 3
    assert "R-MTR-01" in at.chat_message[2].markdown[0].value

    at.chat_input[0].set_value("I have all the documents").run()
    assert not at.exception
    assert "Ready to submit" in at.chat_message[4].markdown[0].value

    at.sidebar.button[0].click().run()
    assert not at.exception
    assert len(at.chat_message) == 1
