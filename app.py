"""Streamlit dashboard for running and reviewing the SOP pipeline."""

from base64 import b64encode
from html import escape
import json
import logging
from pathlib import Path

import streamlit as st

from sop_pipeline.cli import run_and_export
from sop_pipeline.run_store import database_path, load_saved_run, saved_runs
from sop_pipeline.workflow import DEMO_CASES, read
from demo.college_crisis.main import (
    HERE as COLLEGE_FOLDER,
    CollegeScenario,
    build_scenario_review,
    load_example,
    review_scenario,
    run_drill,
)

OUTPUT = Path("outputs")
FULL_MANUAL = "college-manual"
CASE_LABELS = {
    "college_crisis": "College drill",
    FULL_MANUAL: "Full manual",
    "complete-manual": "Healthcare handoff manual",
    "supported": "Supported evidence",
    "missing_evidence": "Missing evidence",
    "retry_recovery": "Retry recovery",
    "missing_plan_contents": "Partial support",
    "full_handoff": "Full handoff chapter",
    "confidentiality_supported": "Confidentiality supported",
    "confidentiality_missing_evidence": "Confidentiality unresolved",
}
REPORTS = {
    "SOP": "sop_manual.md",
    "Evidence": "evidence_report.md",
    "References": "references.md",
    "Run log": "review_summary.json",
}
VERDICTS = {
    "supported": ("Supported", "green", ":material/check_circle:"),
    "partially_supported": ("Partially supported", "orange", ":material/adjust:"),
    "unresolved": ("Unresolved", "orange", ":material/warning:"),
}
QUICK_RUNS = (
    (FULL_MANUAL, "Review five college chapters and their publication audit.",
     "Run full manual", ":material/description:"),
    ("retry_recovery", "Follow a rejected search, a refined query, and an accepted citation.",
     "Run retry demo", ":material/refresh:"),
    ("missing_evidence", "See how the pipeline records a question when a supporting passage is missing.",
     "Run missing-evidence demo", ":material/search:"),
)
LOGGER = logging.getLogger(__name__)


def show_verdict(status):
    label, color, icon = VERDICTS[status]
    st.badge(label, color=color, icon=icon)


def submit_run(provider, scope):
    try:
        with st.spinner("Searching sources and reviewing the draft…"):
            case = None if scope == FULL_MANUAL else scope
            _, directory = run_and_export(provider.lower(), OUTPUT, case=case, college_manual=scope == FULL_MANUAL)
            st.session_state["latest_run"] = load_saved_run(directory)
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, IndexError) as error:
        message = str(error)
        if message.startswith(("Set GROQ_API_KEY", "Groq ")):
            st.error(message)
        else:
            LOGGER.error("Dashboard run failed: %s", type(error).__name__)
            st.error("The pipeline could not complete the run. Check the terminal for details.")


def recent_runs(limit=12):
    return [
        (OUTPUT / row["run_id"], row)
        for row in saved_runs(OUTPUT)
        if row["case"] in CASE_LABELS and row["status"] in VERDICTS and row["provider"] in {"groq", "mock"}
    ][:limit]


def history_panel(expanded=False):
    with st.expander("Recent runs", icon=":material/history:", expanded=expanded):
        try:
            runs = recent_runs(limit=None if expanded else 12)
        except OSError as error:
            st.error(f"Saved runs could not be opened. {error}")
            return
        if not runs:
            st.caption("Reports you generate will appear here.")
            return
        directories = {}
        labels = {}
        for path, result in runs:
            directories[path.name] = path
            timestamp = result["created_at"][:16].replace("T", " ")
            provider = "Groq" if result["provider"] == "groq" else "Mock"
            labels[path.name] = f"{CASE_LABELS[result['case']]} · {provider} · {timestamp} UTC"
        selection = st.selectbox("Saved run", tuple(directories), format_func=labels.__getitem__, key="saved_run")
        if st.button("Open saved run", key="open_saved_run", icon=":material/folder_open:", width="stretch"):
            try:
                directory = directories[selection]
                st.session_state["latest_run"] = load_saved_run(directory)
            except (OSError, KeyError, TypeError, ValueError):
                st.error("These saved reports failed verification. Generate a fresh run or restore the original files.")


def run_panel(presets_available):
    with st.sidebar:
        st.header("Run settings", anchor=False)
        if presets_available:
            with st.form("run_settings"):
                provider = st.radio("Provider", ("Mock", "Groq"), horizontal=True, key="provider")
                scope = st.selectbox(
                    "Run scope", (FULL_MANUAL, *DEMO_CASES), format_func=CASE_LABELS.__getitem__, key="case",
                )
                submitted = st.form_submit_button("Run pipeline", type="primary", width="stretch")
            if submitted:
                submit_run(provider, scope)
        else:
            st.caption("The handoff presets need scenario records in data/scenarios.json.")
        inputs = sorted((COLLEGE_FOLDER / "test_cases").glob("*.json"))
        if inputs:
            with st.form("college_form"):
                choice = st.selectbox(
                    "College scenario", inputs, format_func=lambda p: p.stem.replace("_", " ").capitalize(),
                    key="college_case",
                )
                custom_text = st.text_area(
                    "Your synthetic scenario", help="Optional. Choose the matching scenario type above.",
                    key="college_input",
                )
                college_provider = st.radio("College provider", ("Mock", "Groq"), horizontal=True)
                launch = st.form_submit_button("Run college drill")
            if launch:
                try:
                    if custom_text.strip():
                        scenario = CollegeScenario(
                            kind=choice.stem, organization="Demo Engineering College", country="India",
                            audience="Faculty and hostel wardens", situation=custom_text,
                        )
                        directory = review_scenario(scenario, OUTPUT, college_provider.lower())
                    else:
                        directory = run_drill(choice, OUTPUT, college_provider.lower())
                    st.session_state["latest_run"] = load_saved_run(directory)
                except (OSError, RuntimeError, ValueError) as error:
                    st.error(f"College scenario could not run: {error}")
        history_panel()


def show_quick_runs():
    st.header("Start with a mock run", anchor=False)
    grid = st.grid(3, min_column_width=210, gap="medium")
    for scope, detail, label, icon in QUICK_RUNS:
        with grid.cell():
            with st.container(border=True, height="stretch"):
                st.subheader(CASE_LABELS[scope], icon=icon, anchor=False)
                st.write(detail)
                st.space("stretch")
                if st.button(label, key=f"quick_{scope}", width="stretch"):
                    submit_run("mock", scope)


def show_manual(chapters):
    for chapter in chapters:
        st.subheader(chapter["chapter"]["title"], anchor=False)
        st.caption(chapter["scenario"]["description"])
        for title, section in chapter["sections"].items():
            with st.container(border=True):
                with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
                    st.markdown("#### " + title)
                    show_verdict(section["status"])
                st.caption(section["question"])
                passage = section["passage"]
                if passage:
                    procedure = passage["procedure"]
                    st.markdown(f"**{procedure['role']}**. {procedure['action']}")
                    st.markdown(f"> {passage['excerpt']}")
                    st.caption(f"{passage['id']} · {passage['locator']}")
                else:
                    if section.get("staff_response"):
                        st.markdown(f"**Staff response:** “{section['staff_response']}”")
                    if section.get("follow_up"):
                        st.markdown("**Reviewer follow-up**")
                        st.markdown("\n".join(f"{n}. {step}" for n, step in enumerate(section["follow_up"], 1)))
                    else:
                        st.warning("Supporting evidence is required. Refer this section for review.")


def show_evidence(chapters):
    decision = st.segmented_control(
        "Attempt verdict", ("All attempts", "Accepted", "Rejected"),
        default="All attempts", required=True, key="attempt_verdict",
    )
    any_match = False
    for chapter in chapters:
        matching_sections = []
        for title, section in chapter["sections"].items():
            attempts = [
                (number, attempt)
                for number, attempt in enumerate(section["attempts"], 1)
                if decision == "All attempts" or attempt["accepted"] == (decision == "Accepted")
            ]
            if attempts:
                matching_sections.append((title, section, attempts))
        if not matching_sections:
            continue
        any_match = True
        st.subheader(chapter["chapter"]["title"], anchor=False)
        for title, section, attempts in matching_sections:
            st.markdown("#### " + title)
            st.caption(section["question"])
            for number, attempt in attempts:
                verdict = "Accepted" if attempt["accepted"] else "Rejected"
                icon = ":material/check_circle:" if attempt["accepted"] else ":material/warning:"
                with st.expander(f"Attempt {number} · {verdict}", expanded=True, icon=icon):
                    st.caption("Search query")
                    st.code(attempt["query"], language=None, wrap_lines=True)
                    st.caption("Retrieved passages")
                    if attempt["matches"]:
                        for passage in attempt["matches"]:
                            st.markdown(f"**{passage['id']}** · {passage['locator']}")
                            st.write(passage["excerpt"])
                    else:
                        st.write("No passages retrieved.")
                    citation = attempt.get("citation")
                    st.caption(f"Proposed citation: {citation or 'None'}")
                    procedure = attempt.get("procedure")
                    if procedure:
                        st.write(f"{procedure['role']}. {procedure['action']}")
                    st.caption("Workflow decision")
                    st.text(attempt["reason"])
                    if attempt.get("reviewed_by") == "agent":
                        feedback = attempt["review"]["reason"]
                        if feedback != attempt["reason"]:
                            st.caption("Reviewer feedback")
                            st.text(feedback)
                    elif attempt.get("reviewed_by") == "pipeline":
                        st.caption("The pipeline handled this attempt without calling the reviewer.")
    if not any_match:
        st.info("No attempts match this filter.")


def show_references(chapters):
    references = {
        section["passage"]["id"]: (section["passage"], section["source"])
        for chapter in chapters
        for section in chapter["sections"].values()
        if section["passage"]
    }
    if not references:
        st.info("No passage was accepted in this run.")
    for passage, source in references.values():
        with st.container(border=True):
            st.markdown(f"#### {passage['id']}")
            st.write(f"{source['authority']} · {source['title']} · {source['date']}")
            st.caption(f"{source['jurisdiction']} · {passage['locator']}")
            st.write(passage["excerpt"])
            st.link_button(f"Open source for {passage['id']}", source["url"], icon=":material/open_in_new:")


def show_results(result, reports):
    chapters = result.get("chapters", [result])
    sections = [section for chapter in chapters for section in chapter["sections"].values()]
    supported = sum(section["status"] == "supported" for section in sections)
    provider = "Groq" if result["provider"] == "groq" else "Mock"
    if result.get("model"):
        provider = f"{provider} · {result['model']}"
    scope = CASE_LABELS[result["case"]]
    with st.container(border=True, gap="small"):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            with st.container(gap=None, width="content"):
                st.subheader(scope, anchor=False)
                st.caption(f"{provider} · Published for synthetic training" if result.get("document_state") == "published" else f"{provider} · Draft for human review")
            show_verdict(result["status"])
        with st.grid(3, min_column_width=95):
            st.metric("Supported", f"{supported}/{len(sections)}", border=True)
            st.metric("Retries", result["retry_count"], border=True)
            st.metric(
                "Gaps", len(result["unresolved_claims"]), border=True,
                help="Questions that still need supporting evidence.",
            )

    if audit := result.get("audit"):
        with st.expander(f"Publication {audit['publication']} · Audit {audit['score']}/100"):
            for check in audit["checks"]:
                st.write(f"{check['name']} · {check['earned']}/{check['weight']}")
                for reason in check["failures"]:
                    st.caption(reason)
    tabs = st.tabs(tuple(REPORTS))
    views = (show_manual, show_evidence, show_references)
    for index, (label, filename) in enumerate(REPORTS.items()):
        with tabs[index]:
            is_log = label == "Run log"
            st.download_button(
                f"Download {label}",
                reports[filename],
                file_name=filename,
                mime="application/json" if is_log else "text/markdown",
                on_click="ignore",
                icon=":material/download:",
            )
            if is_log:
                st.caption(f"Archived in {database_path(OUTPUT).name} · Run {result['run_id']}")
                with st.expander("Raw run data", icon=":material/code:"):
                    st.code(reports[filename].decode("utf-8"), language="json", wrap_lines=True)
            else:
                views[index](chapters)
                if label == "SOP" and result["case"] == "college_crisis" and result["unresolved_claims"]:
                    st.subheader("Open items", anchor=False)
                    for item in result["unresolved_claims"]:
                        st.write(item)


def show_workspace():
    st.markdown("[← Campus Crisis SOP](./)")
    st.title("Crisis response SOP", anchor=False)
    st.write("Generate a cited draft for synthetic care handoffs. Inspect the evidence behind every step.")
    presets_available = bool(read("data/scenarios.json"))
    run_panel(presets_available)

    if not st.session_state.get("latest_run"):
        welcome = st.empty()
        with welcome.container():
            if presets_available:
                show_quick_runs()
            else:
                st.info("Select a college scenario under Run settings, then click Run college drill.")
        if st.session_state.get("latest_run"):
            welcome.empty()

    latest_run = st.session_state.get("latest_run")
    if latest_run:
        show_results(*latest_run)


def campus_header():
    assets = Path(__file__).resolve().parent / ".streamlit"
    st.html(assets / "campus.css")
    crest = b64encode((assets / "college_crest.svg").read_bytes()).decode("ascii")
    header = (assets / "campus_header.html").read_text(encoding="utf-8")
    st.html(header.format(crest=crest))


def campus_inputs():
    bank = json.loads((COLLEGE_FOLDER / "scenario_bank.json").read_bytes())
    kinds = sorted({record["kind"] for record in bank.values()})
    with st.container(key="campus_controls", gap="xsmall"):
        left, right = st.columns(2, gap="small")
        kind = left.selectbox(
            "Scenario type", kinds, index=kinds.index("privacy_request"), key="campus_kind",
            format_func=lambda value: value.replace("_", " ").capitalize(),
        )
        provider = right.selectbox(
            "Provider", ("mock", "groq"), key="campus_provider",
            format_func={"mock": "Mock", "groq": "Groq (LLM)"}.__getitem__,
        )
        preset = CollegeScenario.model_validate_json(
            (COLLEGE_FOLDER / "test_cases" / f"{kind}.json").read_bytes()
        )
        examples = {
            record["situation"]: key for key, record in bank.items() if record["kind"] == kind
        }
        write_own = "Write my own synthetic scenario"
        situation = st.selectbox(
            "Synthetic scenario", list(dict.fromkeys([preset.situation, *examples, write_own])),
            accept_new_options=True, key=f"campus_example_{kind}",
            help="Select an example, or paste a fictional question and press Enter. "
                 "Choose Write my own synthetic scenario for a multiline editor.",
        )
        if situation == write_own:
            situation = st.text_area(
                "Your synthetic question", key=f"campus_custom_{kind}", max_chars=1000,
                help="Use fictional details that match the selected scenario type.",
            )
        situation = (situation or "").strip()
        scenario = None
        if len(situation) > 1000:
            st.error("Shorten the synthetic scenario to 1,000 characters or fewer.")
        elif situation == preset.situation:
            scenario = preset
        elif situation in examples:
            scenario = load_example(examples[situation])
        elif situation:
            scenario = preset.model_copy(update={"situation": situation, "reported_gap": None})
        with st.container(horizontal=True, horizontal_alignment="right", key="campus_submit"):
            submitted = st.button("Run review", type="primary", key="campus_run", disabled=scenario is None)
    return scenario, provider, submitted


def campus_tabs(result):
    gaps = result["unresolved_claims"]
    open_label = f"Open Items ({len(gaps)})"
    with st.container(key="campus_results"):
        draft, evidence, open_items = st.tabs(["SOP Draft", "Evidence", open_label], default=open_label)
        with draft:
            if result.get("review_decision"):
                st.write(result["review_decision"])
            else:
                show_manual([result])
        with evidence:
            show_evidence([result])
            with st.expander("Sources"):
                show_references([result])
        with open_items:
            for question in gaps:
                st.html(
                    f'<div class="campus-gap"><span class="question">{escape(question)}</span>'
                    '<span class="status">Needs human review</span></div>'
                )
            if not gaps:
                st.write("No open items.")


def show_campus():
    campus_header()
    with st.container(key="campus_heading"):
        st.title("Review a campus scenario", anchor=False)
    scenario, provider, submitted = campus_inputs()
    if scenario is None:
        return
    selection = (scenario.model_dump(), provider)
    if submitted:
        try:
            with st.spinner("Reviewing the scenario…"):
                directory = review_scenario(scenario, OUTPUT, provider)
                result, _ = load_saved_run(directory)
            st.session_state["campus_review_result"] = result
            st.session_state["campus_selection"] = selection
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            st.session_state.pop("campus_selection", None)
            if str(error).startswith(("Set GROQ_API_KEY", "Groq ")):
                st.error(str(error))
            else:
                LOGGER.error("Campus review failed: %s", type(error).__name__)
                st.error("The scenario review could not finish. Check the terminal and try again.")

    if scenario.kind == "friend_report":
        st.warning(
            "Tell a hostel warden or trusted campus staff member now. "
            "If there is immediate danger, call local emergency services.",
            title="Get help for your roommate now", icon=":material/warning:",
        )
        st.caption("Guidance only. No alert was sent.")

    saved = st.session_state.get("campus_selection") == selection
    if saved:
        result = st.session_state["campus_review_result"]
    elif provider == "mock":
        result = build_scenario_review(scenario)
    else:
        return
    with st.container(key="campus_status"):
        st.markdown("**:material/check_circle: Draft saved**" if saved else "**Mock draft preview**")
    campus_tabs(result)


def show_saved_runs():
    campus_header()
    st.title("Saved runs", anchor=False)
    st.markdown("[← Review a campus scenario](./)")
    history_panel(expanded=True)
    if st.session_state.get("latest_run"):
        show_results(*st.session_state["latest_run"])
    st.markdown("[Open SOP workspace](?view=workspace)")


def main():
    view = st.query_params.get("view")
    title = {"workspace": "Mental Wellness SOP workspace", "saved": "Saved runs · Campus Crisis SOP"}
    st.set_page_config(page_title=title.get(view, "Campus Crisis SOP"), page_icon=":material/shield:", layout="wide")
    if view == "workspace":
        show_workspace()
    else:
        with st.container(horizontal_alignment="center"):
            with st.container(width=1000):
                if view == "saved":
                    show_saved_runs()
                else:
                    show_campus()


if __name__ == "__main__":
    main()
