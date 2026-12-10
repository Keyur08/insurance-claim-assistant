"""Evaluation script for the Insurance Claim Checklist Assistant."""
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dialogue.manager import DialogueManager  # noqa: E402
from dialogue.state import (  # noqa: E402
    SLOT_ORDER,
    STAGE_CHECKLIST,
    STAGE_READY,
    STAGE_START,
)

EVAL_TODAY = date(2026, 12, 8)

SCENARIOS: List[Dict[str, Any]] = [
    {
        "id": "UC1",
        "name": "Happy path + all docs ready",
        "turns": [
            "I want to file an accident claim on MT-2001, it happened on 2026-12-05",
            "I have the claim form, ID proof, FIR copy and driving licence",
            "I also have the RC copy, repair estimate and accident photos",
        ],
        "expected_stage": STAGE_READY,
        "expected_slots": {
            "policy_id": "MT-2001",
            "claim_type": "accident",
            "incident_date": "2026-12-05",
        },
        "expected_missing_count": 0,
        "expected_in_last": "Ready to submit",
    },
    {
        "id": "UC2",
        "name": "Multi-turn missing slot filling",
        "turns": [
            "I want to file a claim",
            "HP-1001",
            "hospitalization",
            "yesterday",
        ],
        "expected_stage": STAGE_CHECKLIST,
        "expected_slots": {
            "policy_id": "HP-1001",
            "claim_type": "hospitalization",
            "incident_date": "2026-12-07",
        },
        "expected_in_last": "Discharge summary",
    },
    {
        "id": "UC3",
        "name": "User correction keeps slots and docs",
        "turns": [
            "accident claim on MT-2002 on 2026-12-06",
            "I have the FIR copy",
            "actually it was theft",
        ],
        "expected_stage": STAGE_CHECKLIST,
        "expected_slots": {
            "policy_id": "MT-2002",
            "claim_type": "theft",
            "incident_date": "2026-12-06",
        },
        "expected_in_last": "Non-traceable certificate",
    },
    {
        "id": "UC4",
        "name": "Late filing flagged for manual review",
        "turns": [
            "baggage loss claim on TR-4004 on 2026-09-01",
        ],
        "expected_stage": STAGE_CHECKLIST,
        "expected_slots": {
            "policy_id": "TR-4004",
            "claim_type": "baggage_loss",
            "incident_date": "2026-09-01",
        },
        "expected_late": True,
        "expected_in_last": "manual review",
    },
    {
        "id": "UC5a",
        "name": "Uncovered claim recovery",
        "turns": [
            "HM-3002",
            "flood",
            "fire",
            "2026-12-01",
        ],
        "expected_stage": STAGE_CHECKLIST,
        "expected_slots": {
            "policy_id": "HM-3002",
            "claim_type": "fire",
            "incident_date": "2026-12-01",
        },
        "expected_in_last": "Fire brigade report",
    },
    {
        "id": "UC5b",
        "name": "Expired policy recovery",
        "turns": [
            "hospitalization claim on HP-1003 on 2026-12-01",
            "HP-1001",
        ],
        "expected_stage": STAGE_CHECKLIST,
        "expected_slots": {
            "policy_id": "HP-1001",
            "claim_type": "hospitalization",
            "incident_date": "2026-12-01",
        },
        "expected_in_last": "Hospital bills",
    },
    {
        "id": "N1",
        "name": "Invalid policy + future date + gibberish",
        "turns": [
            "theft claim for HP-9999",
            "MT-2001",
            "2099-01-01",
            "blah blah banana",
            "2026-12-07",
        ],
        "expected_stage": STAGE_CHECKLIST,
        "expected_slots": {
            "policy_id": "MT-2001",
            "claim_type": "theft",
            "incident_date": "2026-12-07",
        },
        "expected_in_last": "Non-traceable certificate",
    },
    {
        "id": "N2",
        "name": "Out-of-scope query + reset",
        "turns": [
            "where is my claim",
            "MT-2001 accident",
            "start over",
        ],
        "expected_stage": STAGE_START,
        "expected_slots": {
            "policy_id": None,
            "claim_type": None,
            "incident_date": None,
        },
        "expected_in_last": "policy ID",
    },
]


def evaluate() -> int:
    rows = []
    total_slots = 0
    matched_slots = 0
    total_turns = 0
    total_ms = 0.0
    passed_tasks = 0

    for sc in SCENARIOS:
        bot = DialogueManager(today=EVAL_TODAY)
        replies: List[str] = []
        turn_times: List[float] = []

        for msg in sc["turns"]:
            t0 = time.perf_counter()
            replies.append(bot.handle(msg))
            turn_times.append((time.perf_counter() - t0) * 1000.0)

        snap = bot.state.snapshot()
        slot_matches = sum(
            1 for k in SLOT_ORDER if snap["slots"].get(k) == sc["expected_slots"].get(k)
        )
        total_slots += len(SLOT_ORDER)
        matched_slots += slot_matches

        ok = (
            snap["stage"] == sc["expected_stage"]
            and slot_matches == len(SLOT_ORDER)
        )
        if "expected_missing_count" in sc:
            ok = ok and len(snap["missing_docs"]) == sc["expected_missing_count"]
        if "expected_late" in sc:
            ok = ok and bool(snap["eligibility"] and snap["eligibility"]["late"] == sc["expected_late"])
        if "expected_in_last" in sc:
            ok = ok and sc["expected_in_last"] in replies[-1]

        if ok:
            passed_tasks += 1

        turns = len(sc["turns"])
        elapsed_ms = sum(turn_times)
        total_turns += turns
        total_ms += elapsed_ms
        rows.append((
            sc["id"],
            sc["name"],
            turns,
            snap["stage"],
            f"{slot_matches}/{len(SLOT_ORDER)}",
            f"{elapsed_ms:.2f}",
            "PASS" if ok else "FAIL",
        ))

    header = f"{'ID':<5} {'Scenario':<40} {'Turns':>5} {'Stage':<10} {'Slots':>5} {'Time(ms)':>9} {'Result':>6}"
    print(header)
    print("-" * len(header))
    for r in rows:
        print(f"{r[0]:<5} {r[1]:<40} {r[2]:>5} {r[3]:<10} {r[4]:>5} {r[5]:>9} {r[6]:>6}")

    n = len(SCENARIOS)
    print("\nSummary Metrics")
    print("---------------")
    print(f"Task Success Rate : {passed_tasks}/{n} ({100.0 * passed_tasks / n:.1f}%)")
    print(f"Slot Accuracy     : {matched_slots}/{total_slots} ({100.0 * matched_slots / total_slots:.1f}%)")
    print(f"Avg Turns / Task  : {total_turns / n:.2f}")
    print(f"Avg Response Time : {total_ms / total_turns:.3f} ms/turn")

    return 0 if passed_tasks == n else 1


if __name__ == "__main__":
    raise SystemExit(evaluate())
