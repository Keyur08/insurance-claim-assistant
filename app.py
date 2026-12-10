import streamlit as st

from dialogue.manager import CLAIM_LABELS, DialogueManager
from dialogue.state import (
    STAGE_CHECKLIST,
    STAGE_COLLECTING,
    STAGE_READY,
    STAGE_REJECTED,
    STAGE_START,
)

INITIAL_GREETING = "Hello! What is your policy ID, and what would you like to claim for?"

STAGE_LABELS = {
    STAGE_START: "Start",
    STAGE_COLLECTING: "Collecting details",
    STAGE_REJECTED: "Needs correction",
    STAGE_CHECKLIST: "Checklist ready",
    STAGE_READY: "Ready to submit",
}


def _init_session() -> None:
    if "bot" not in st.session_state:
        st.session_state.bot = DialogueManager()
    if "messages" not in st.session_state:
        st.session_state.messages = [{"role": "assistant", "content": INITIAL_GREETING}]


def _reset_chat() -> None:
    st.session_state.bot.reset()
    st.session_state.messages = [{"role": "assistant", "content": INITIAL_GREETING}]


def _render_sidebar(snap: dict) -> None:
    with st.sidebar:
        st.header("Claim Summary")
        if st.button("Start New Claim", use_container_width=True):
            _reset_chat()
            st.rerun()

        stage = snap["stage"]
        st.markdown(f"**Stage:** {STAGE_LABELS.get(stage, stage)} &nbsp;|&nbsp; **Turns:** {snap['turns']}")

        slots = snap["slots"]
        claim_display = CLAIM_LABELS.get(slots["claim_type"], slots["claim_type"]) if slots["claim_type"] else "—"
        st.subheader("Collected Details")
        st.markdown(
            f"- **Policy ID:** `{slots['policy_id'] or '—'}`\n"
            f"- **Claim Type:** {claim_display}\n"
            f"- **Incident Date:** `{slots['incident_date'] or '—'}`"
        )

        elig = snap["eligibility"]
        if elig:
            st.subheader("Eligibility")
            if not elig["ok"]:
                st.error(elig["reason"])
            elif elig["late"]:
                st.warning(f"{elig['rule_id']} · Late filing (manual review)")
            else:
                st.success(f"{elig['rule_id']} · Eligible ({elig['days_since']}/{elig['deadline_days']} days)")

        checklist = snap["checklist"]
        if checklist:
            missing = set(snap["missing_docs"])
            ready_count = len(checklist) - len(missing)
            st.subheader(f"Checklist ({ready_count}/{len(checklist)})")
            st.progress(ready_count / len(checklist))
            for doc in checklist:
                mark = "✅" if doc not in missing else "⬜"
                st.markdown(f"{mark} {doc}")

        with st.expander("Sample Policies"):
            st.markdown(
                "- `HP-1001` (Health: hospitalization, day_care, maternity)\n"
                "- `HP-1002` (Health: hospitalization, day_care)\n"
                "- `HP-1003` (Health: expired)\n"
                "- `MT-2001`, `MT-2002` (Motor: accident, theft, windshield)\n"
                "- `MT-2003` (Motor: accident only)\n"
                "- `HM-3001` (Home: fire, flood, burglary)\n"
                "- `HM-3002` (Home: fire, burglary)\n"
                "- `TR-4004` (Travel: 2026-08-25 to 2026-09-20)\n"
                "- `TR-4005` (Travel: 2026-11-15 to 2026-12-15)"
            )


def main() -> None:
    st.set_page_config(
        page_title="Insurance Claim Checklist Assistant",
        page_icon="🛡️",
        layout="wide",
    )
    _init_session()

    st.title("Insurance Claim Checklist Assistant")
    st.caption("Project #23 · Synthetic policies and rules · Type 'help' or 'start over' anytime.")

    _render_sidebar(st.session_state.bot.state.snapshot())

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"].replace("\n", "  \n"))

    prompt = st.chat_input("Describe your claim or enter your policy ID...")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        reply = st.session_state.bot.handle(prompt)
        st.session_state.messages.append({"role": "assistant", "content": reply})
        st.rerun()


if __name__ == "__main__":
    main()
