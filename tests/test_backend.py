"""Unit tests for backend/service.py (Person 1).

Run from the repo root:  pytest tests/test_backend.py -v
A fixed AS_OF date keeps deadline tests reproducible.
"""

import pytest

from backend import service

AS_OF = "2026-12-01"


# ---- get_policy ---------------------------------------------------------

def test_get_policy_found_ignores_case_and_spaces():
    policy = service.get_policy("  hp-1001 ")
    assert policy is not None
    assert policy["policy_type"] == "health"


def test_get_policy_unknown_returns_none():
    assert service.get_policy("XYZ-999") is None
    assert service.get_policy("") is None


# ---- build_checklist (UC1, UC3) ----------------------------------------

def test_checklist_health_hospitalization():
    checklist = service.build_checklist("health", "hospitalization")
    assert checklist == [
        "Claim form", "Policyholder ID proof",
        "Discharge summary", "Hospital bills", "Prescriptions", "Cancelled cheque",
    ]


def test_checklist_changes_when_claim_type_corrected():
    theft = service.build_checklist("motor", "theft")
    accident = service.build_checklist("motor", "accident")
    assert "Non-traceable certificate" in theft
    assert "Non-traceable certificate" not in accident
    assert "Repair estimate" in accident


def test_checklist_unknown_claim_type_raises():
    with pytest.raises(ValueError):
        service.build_checklist("health", "theft")


# ---- check_eligibility (UC5, N2) ----------------------------------------

def test_eligible_within_deadline():
    policy = service.get_policy("MT-2002")
    result = service.check_eligibility(policy, "accident", "2026-11-28", as_of=AS_OF)
    assert result["ok"] is True
    assert result["late"] is False
    assert result["rule_id"] == "R-MTR-01"


def test_late_filing_is_flagged_for_review():
    policy = service.get_policy("TR-4004")
    result = service.check_eligibility(policy, "baggage_loss", "2026-09-02", as_of=AS_OF)
    assert result["ok"] is True
    assert result["late"] is True
    assert result["needs_review"] is True
    assert result["rule_id"] == "R-TRV-01"
    assert result["days_since"] == 90


def test_claim_type_not_covered():
    policy = service.get_policy("HP-1001")  # health policy
    result = service.check_eligibility(policy, "theft", "2026-11-28", as_of=AS_OF)
    assert result["ok"] is False
    assert "does not cover" in result["reason"]


def test_expired_policy_rejected():
    policy = service.get_policy("HP-1003")
    result = service.check_eligibility(policy, "hospitalization", "2025-06-01", as_of=AS_OF)
    assert result["ok"] is False
    assert "expired" in result["reason"]


def test_future_incident_date_rejected():
    policy = service.get_policy("MT-2002")
    result = service.check_eligibility(policy, "accident", "2026-12-25", as_of=AS_OF)
    assert result["ok"] is False
    assert "future" in result["reason"]


def test_incident_outside_policy_period_rejected():
    policy = service.get_policy("MT-2002")  # starts 2026-06-01
    result = service.check_eligibility(policy, "accident", "2026-05-15", as_of=AS_OF)
    assert result["ok"] is False
    assert "outside the policy period" in result["reason"]


def test_missing_policy_rejected():
    result = service.check_eligibility(None, "accident", "2026-11-28", as_of=AS_OF)
    assert result["ok"] is False


# ---- find_missing / summarize_claim (UC4) -------------------------------

def test_find_missing_case_insensitive():
    checklist = service.build_checklist("health", "hospitalization")
    have = ["claim form", "HOSPITAL BILLS", "Policyholder ID proof"]
    assert service.find_missing(checklist, have) == [
        "Discharge summary", "Prescriptions", "Cancelled cheque",
    ]


def test_summary_incomplete_and_complete():
    checklist = service.build_checklist("motor", "windshield")
    partial = service.summarize_claim(checklist, ["Claim form"])
    assert partial["ready"] == 1
    assert partial["status"].startswith("Incomplete")

    full = service.summarize_claim(checklist, checklist)
    assert full["missing"] == []
    assert full["status"] == "Ready to submit"


# ---- data integrity -----------------------------------------------------

def test_every_covered_claim_has_a_rule():
    for pid in ["HP-1001", "HP-1002", "HP-1003", "MT-2001", "MT-2002",
                "MT-2003", "HM-3001", "HM-3002", "TR-4004", "TR-4005"]:
        policy = service.get_policy(pid)
        for claim in policy["covered_claims"]:
            assert service.get_rule(policy["policy_type"], claim) is not None, (pid, claim)
