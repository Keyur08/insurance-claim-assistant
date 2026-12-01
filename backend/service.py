import json
from datetime import date
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@lru_cache(maxsize=1)
def _load_policies():
    with open(DATA_DIR / "policies.json", encoding="utf-8") as f:
        raw = json.load(f)
    return {p["policy_id"].upper(): p for p in raw["policies"]}


@lru_cache(maxsize=1)
def _load_rules():
    with open(DATA_DIR / "claim_rules.json", encoding="utf-8") as f:
        return json.load(f)


def _to_date(value):
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def _normalize_doc(name):
    return " ".join(name.lower().split())


def get_policy(policy_id):
    if not policy_id:
        return None
    return _load_policies().get(policy_id.strip().upper())


def list_claim_types(policy_type):
    return list(_load_rules()["claim_rules"].get(policy_type, {}).keys())


def get_rule(policy_type, claim_type):
    return _load_rules()["claim_rules"].get(policy_type, {}).get(claim_type)


def build_checklist(policy_type, claim_type):
    rule = get_rule(policy_type, claim_type)
    if rule is None:
        raise ValueError(f"No rule for claim type '{claim_type}' under '{policy_type}'")
    return list(_load_rules()["common_documents"]) + list(rule["required_documents"])


def check_eligibility(policy, claim_type, incident_date, as_of=None):
    # as_of is "today" - passed in tests so results don't change with the date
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
    if rule is None:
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

    # late claims are still allowed but sent for manual review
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


def find_missing(checklist, docs_have):
    have = {_normalize_doc(d) for d in docs_have}
    return [doc for doc in checklist if _normalize_doc(doc) not in have]


def summarize_claim(checklist, docs_have):
    missing = find_missing(checklist, docs_have)
    ready_docs = [d for d in checklist if d not in missing]
    return {
        "total": len(checklist),
        "ready": len(ready_docs),
        "ready_docs": ready_docs,
        "missing": missing,
        "status": "Ready to submit" if not missing else "Incomplete - not ready to submit",
    }
