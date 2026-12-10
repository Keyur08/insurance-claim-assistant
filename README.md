# Insurance Claim Checklist Assistant

Conversational AI (S1-26_AIMLCZG521), Assignment 1, Phase I. **Project #23**

Project No. = ((5212 + 5491 + 5065 + 5192) mod 38) + 1 = (20960 mod 38) + 1 = 22 + 1 = **23**

A multi-turn assistant that asks for the policy and claim type, checks sample
rules, builds a document checklist and flags missing documents. All data is
synthetic.

## Setup

```bash
git clone https://github.com/Keyur08/insurance-claim-assistant.git
cd insurance-claim-assistant
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run

```bash
pytest -v                 # all unit and end-to-end tests
python eval/run_eval.py   # evaluation metrics across scenarios
python cli.py             # terminal chat
streamlit run app.py      # web UI
```

## Project structure

| Path | Owner | Purpose |
|---|---|---|
| `data/policies.json` | Person 1 | 10 synthetic policies (health, motor, home, travel) |
| `data/claim_rules.json` | Person 1 | Required documents, filing deadlines, rule IDs |
| `backend/service.py` | Person 1 | Policy lookup, checklist, eligibility, missing documents |
| `nlu/` | Person 2 | Intent detection, slot extraction, validation |
| `dialogue/` | Person 3 | Conversation state, slot filling, corrections |
| `cli.py` | Person 3 | Terminal chat interface |
| `app.py`, `eval/run_eval.py` | Person 4 | Streamlit web UI, evaluation metrics |
| `tests/` | All | Backend, dialogue, and end-to-end tests |

## Module interfaces

```python
# backend/service.py  (Person 1, done)
get_policy(policy_id) -> dict | None
list_claim_types(policy_type) -> list[str]
build_checklist(policy_type, claim_type) -> list[str]          # raises ValueError if unknown
check_eligibility(policy, claim_type, incident_date, as_of=None) -> dict
    # {ok, reason, rule_id, late, needs_review, deadline_days, days_since}
find_missing(checklist, docs_have) -> list[str]
summarize_claim(checklist, docs_have) -> dict
    # {total, ready, ready_docs, missing, status}

# nlu/  (Person 2)
parse(text) -> {"intent": str, "slots": {"policy_id", "claim_type", "incident_date", "docs_have"}}
validate(slot, value) -> (ok: bool, error_msg: str)

# dialogue/manager.py  (Person 3)
DialogueManager().handle(user_text) -> str
```

Claim type keys used everywhere: `hospitalization`, `day_care`, `maternity`,
`accident`, `theft`, `windshield`, `fire`, `flood`, `burglary`,
`baggage_loss`, `medical_emergency`, `trip_cancellation`.

## Test policies

| Policy | Type | Notes |
|---|---|---|
| HP-1001 | health | active; hospitalization, day_care, maternity |
| HP-1002 | health | active; no maternity |
| HP-1003 | health | **expired** |
| MT-2001, MT-2002 | motor | active; accident, theft, windshield |
| MT-2003 | motor | active; accident only |
| HM-3001 | home | active; fire, flood, burglary |
| HM-3002 | home | active; no flood |
| TR-4004 | travel | trip 2026-08-25 to 2026-09-20 (late-filing case) |
| TR-4005 | travel | trip 2026-11-15 to 2026-12-15 |

## Team

| Member | Role |
|---|---|
| Keyur (coordinator) | Person 1: Data & Backend |
| Dhruv | Person 2: NLU |
| Deepak | Person 3: Dialogue Manager |
| Blank | Person 4: UI, Tests & Evaluation |

## Data and AI disclosure

All policies and rules are synthetic, made for this coursework. AI assistance
is disclosed in the report.
