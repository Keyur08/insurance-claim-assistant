"""Backend service for the Insurance Claim Checklist Assistant.

Owner: Person 1 (Data & Backend).

All data is synthetic and loaded from the JSON files in ``data/``.
The dialogue manager calls these functions; they never talk to the user
directly and never print. Every function is deterministic so it can be
unit tested.

Public functions (the contract other modules rely on):
    get_policy(policy_id)                                -> dict | None
    list_claim_types(policy_type)                        -> list[str]
    build_checklist(policy_type, claim_type)             -> list[str]
    check_eligibility(policy, claim_type, incident_date) -> dict
    find_missing(checklist, docs_have)                   -> list[str]
    summarize_claim(checklist, docs_have)                -> dict
"""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


# --------------------------------------------------------------------------
# Data loading
# --------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _load_policies() -> dict[str, dict]:
    """Return all policies keyed by policy_id (upper case)."""
    with open(DATA_DIR / "policies.json", encoding="utf-8") as f:
        raw = json.load(f)
    return {p["policy_id"].upper(): p for p in raw["policies"]}


@lru_cache(maxsize=1)
def _load_rules() -> dict:
    with open(DATA_DIR / "claim_rules.json", encoding="utf-8") as f:
        return json.load(f)


def _to_date(value: date | str) -> date:
    """Accept a date object or an ISO string (YYYY-MM-DD)."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def _normalize_doc(name: str) -> str:
    """Lower-case, trimmed form of a document name, used for matching."""
    return " ".join(name.lower().split())


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def get_policy(policy_id: str) -> dict | None:
    """Look up a policy by ID. Case and surrounding spaces are ignored.

    Returns the policy dict, or None if no such policy exists.
    """
    if not policy_id:
        return None
    return _load_policies().get(policy_id.strip().upper())


def list_claim_types(policy_type: str) -> list[str]:
    """All claim types the rules define for a policy type (e.g. 'motor')."""
    return list(_load_rules()["claim_rules"].get(policy_type, {}).keys())


def get_rule(policy_type: str, claim_type: str) -> dict | None:
    """The rule entry for a policy type + claim type, or None."""
    return _load_rules()["claim_rules"].get(policy_type, {}).get(claim_type)


def build_checklist(policy_type: str, claim_type: str) -> list[str]:
    """Documents needed for this claim: common documents + claim-specific ones.

    Raises ValueError if the claim type does not exist for the policy type.
    """
    rule = get_rule(policy_type, claim_type)
    if rule is None:
        raise ValueError(
            f"No rule for claim type '{claim_type}' under policy type '{policy_type}'."
        )
    common = _load_rules()["common_documents"]
    return list(common) + list(rule["required_documents"])


def check_eligibility(
    policy: dict | None,
    claim_type: str,
    incident_date: date | str,
    as_of: date | str | None = None,
) -> dict:
    """Check a claim against the policy and the sample rules.

    Checks, in order:
      1. policy exists
      2. policy status is active
      3. claim type is covered by this policy
      4. incident date is not in the future
      5. incident date falls inside the policy period
      6. filing deadline (days since incident) -> late claims are flagged

    ``as_of`` is "today" for the deadline check; defaults to date.today().
    Passing it explicitly keeps tests reproducible.

    Returns a dict:
        ok            bool       claim can proceed (possibly with review)
        reason        str        human-readable explanation
        rule_id       str|None   the rule that was applied
        late          bool       filed after the deadline
        needs_review  bool       must be reviewed by an agent
        deadline_days int|None   filing window from the rule
        days_since    int|None   days between incident and as_of
    """
    result = {
        "ok": False,
        "reason": "",
        "rule_id": None,
        "late": False,
        "needs_review": False,
        "deadline_days": None,
        "days_since": None,
    }

    if policy is None:
        result["reason"] = "Policy not found."
        return result

    if policy["status"] != "active":
        result["reason"] = f"Policy {policy['policy_id']} is {policy['status']}, so claims cannot be filed."
        return result

    if claim_type not in policy["covered_claims"]:
        covered = ", ".join(policy["covered_claims"])
        result["reason"] = (
            f"Policy {policy['policy_id']} ({policy['policy_type']}) does not cover "
            f"'{claim_type}'. It covers: {covered}."
        )
        return result

    rule = get_rule(policy["policy_type"], claim_type)
    if rule is None:  # data inconsistency: covered but no rule defined
        result["reason"] = f"No claim rule defined for '{claim_type}'."
        result["needs_review"] = True
        return result
    result["rule_id"] = rule["rule_id"]
    result["deadline_days"] = rule["filing_deadline_days"]

    incident = _to_date(incident_date)
    today = _to_date(as_of) if as_of else date.today()

    if incident > today:
        result["reason"] = "Incident date is in the future."
        return result

    start, end = _to_date(policy["start_date"]), _to_date(policy["end_date"])
    if not (start <= incident <= end):
        result["reason"] = (
            f"Incident date {incident.isoformat()} is outside the policy period "
            f"({start.isoformat()} to {end.isoformat()})."
        )
        return result

    days_since = (today - incident).days
    result["days_since"] = days_since
    result["ok"] = True

    if days_since > rule["filing_deadline_days"]:
        result["late"] = True
        result["needs_review"] = True
        result["reason"] = (
            f"Late filing: rule {rule['rule_id']} requires filing within "
            f"{rule['filing_deadline_days']} days, but it has been {days_since} days. "
            "The claim will be flagged for manual review."
        )
    else:
        result["reason"] = (
            f"Eligible under rule {rule['rule_id']} "
            f"({days_since} of {rule['filing_deadline_days']} days used)."
        )
    return result


def find_missing(checklist: list[str], docs_have: list[str]) -> list[str]:
    """Documents in the checklist that the user does not have.

    Matching ignores case and extra spaces. Order follows the checklist.
    """
    have = {_normalize_doc(d) for d in docs_have}
    return [doc for doc in checklist if _normalize_doc(doc) not in have]


def summarize_claim(checklist: list[str], docs_have: list[str]) -> dict:
    """Readiness summary used for the final answer to the user.

    Returns {total, ready, ready_docs, missing, status} where status is
    'Ready to submit' or 'Incomplete - not ready to submit'.
    """
    missing = find_missing(checklist, docs_have)
    ready_docs = [d for d in checklist if d not in missing]
    return {
        "total": len(checklist),
        "ready": len(ready_docs),
        "ready_docs": ready_docs,
        "missing": missing,
        "status": "Ready to submit" if not missing else "Incomplete - not ready to submit",
    }
