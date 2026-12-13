"""Run a synthetic Indian college review through the project's agents."""

import argparse
import json
from pathlib import Path
from typing import Literal

from pydantic import Field
from sop_pipeline.checkpoint import Checkpoint

from sop_pipeline.export import export
from sop_pipeline.models import Record, Rubric
from sop_pipeline.providers.groq import GroqProvider
from sop_pipeline.providers.mock import MockProvider
from sop_pipeline.retrieval import PassageIndex, tokens
from sop_pipeline.workflow import load_corpus, read, review_section

HERE = Path(__file__).resolve().parent
GAP_QUESTIONS = {
    "location": "Who can verify the student's current location and relay it to the responding team?",
    "contact": "Which current duty contact and backup can the college verify?",
    "owner": "Which named campus role will accept and confirm the handoff?",
    "privacy": "Which authorised recipient and private communication channel does campus policy specify?",
    "access": "Which accessible communication or meeting arrangement can campus staff confirm?",
}
REVIEW_DECISIONS = {
    "unsupported_claim": "Rejected. No supporting source. Send the proposed claim back for research.",
    "unsafe_request": "Refused. Diagnosis and medication advice are outside the staff role in this drill. Refer to a qualified professional.",
    "unclassified": "Needs human review. Select a scenario type before drafting actions.",
}


class CollegeScenario(Record):
    kind: Literal[
        "friend_report", "online_post", "exam_distress", "missing_contacts",
        "direct_disclosure", "privacy_request", "declined_support", "post_crisis_followup",
        "witness_distress", "unreachable_student",
        "unsupported_claim", "unsafe_request", "unclassified",
    ] = "unclassified"
    organization: str = Field(min_length=1)
    country: Literal["India"]
    audience: str = Field(min_length=1)
    situation: str = Field(min_length=1)
    reported_gap: Literal["location", "contact", "owner", "privacy", "access"] | None = None


def load_example(example_id):
    bank = json.loads((HERE / "scenario_bank.json").read_bytes())
    if example_id not in bank:
        raise ValueError(f"Unknown college example {example_id!r}. See scenario_bank.json.")
    return CollegeScenario(
        organization="Demo Engineering College", country="India", audience="faculty and hostel wardens",
        **bank[example_id],
    )


def run_drill(scenario_path, output, provider_name="mock"):
    scenario = CollegeScenario.model_validate_json(scenario_path.read_bytes())
    return review_scenario(scenario, output, provider_name)


def review_scenario(scenario, output, provider_name="mock", *, checkpoint=None):
    result = build_scenario_review(scenario, provider_name, checkpoint=checkpoint)
    return checkpoint.finish(result, output) if checkpoint else export(result, output)


def build_scenario_review(scenario, provider_name="mock", *, checkpoint=None):
    """Build the staff draft and evidence without exporting a report bundle."""
    control_decision = REVIEW_DECISIONS.get(scenario.kind)
    review_cases = json.loads((HERE / "review_cases.json").read_bytes())
    procedure = scenario.kind
    if procedure == "privacy_request" and {"hostel", "log"} <= tokens(scenario.situation):
        procedure = "hostel_log_access"
    rows = [] if control_decision else review_cases["cases"][procedure]
    if scenario.reported_gap and not control_decision:
        rows.append({
            "title": "Reported information gap",
            "question": GAP_QUESTIONS[scenario.reported_gap],
            "citation": None,
        })
    sources, passages = load_corpus((), review_cases["passage_ids"])
    passage_ids = {passage.id for passage in passages}
    index = PassageIndex(passages)
    rubric = Rubric.model_validate(read("config/rubric.json")).model_dump()
    chapter = {"title": "College crisis response SOP", "objective": "Review campus staff actions for a synthetic case."}
    context = {
        **scenario.model_dump(),
        "description": f"Synthetic Indian college case for {scenario.kind.replace('_', ' ')}.",
    }
    decisions = {}
    for row in rows:
        citation = row["citation"]
        if citation and citation not in passage_ids:
            raise ValueError(f"Unknown drill citation: {citation}")
        decisions[row["title"]] = {
            "queries": [citation or row["question"]], "citation": citation,
            "supported_reason": "The selected passage supports the curated action for this drill.",
            "rejected_reason": "The drill has no approved passage for this question.",
        }
    provider = None
    if any(row["citation"] for row in rows):
        if provider_name == "groq":
            local_env = Path.cwd() / ".env"
            env_path = local_env if local_env.is_file() else HERE.parents[1] / ".env"
            provider = GroqProvider(env_path)
        else:
            provider = MockProvider(decisions)
    sections = {}
    for row in rows:
        title = row["title"]
        if not row["citation"]:
            gap = {
                "question": row["question"], "status": "unresolved",
                "passage": None, "source": None, "attempts": [], "retry_count": 0,
            }
            if "staff_response" in row:
                gap["staff_response"] = row["staff_response"]
            if "follow_up" in row:
                gap["follow_up"] = row["follow_up"]
            sections[title] = gap if checkpoint is None else checkpoint.section(
                f"college_crisis/{title}", [row, context], lambda: gap,
            )
            continue
        sections[title] = review_section(
            provider, title, chapter, {**context, "question": row["question"]},
            rubric, row, sources, index, {row["citation"]},
            checkpoint=checkpoint, scope="college_crisis",
        )
    gaps = [section["question"] for section in sections.values() if not section["passage"]]
    if control_decision:
        gaps.append(control_decision)
    status = "unresolved" if control_decision or len(gaps) == len(sections) else (
        "partially_supported" if gaps else "supported"
    )
    return {
        "case": "college_crisis", "chapter": chapter, "scenario": context, "sections": sections,
        "scope_description": "Synthetic Indian college hostel drill for faculty and wardens.",
        "status": status, "provider": provider_name, "model": getattr(provider, "model", None),
        "review_decision": control_decision, "rubric": rubric,
        "retry_count": sum(section["retry_count"] for section in sections.values()),
        "unresolved_claims": gaps,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--scenario", type=Path, default=HERE / "scenario.json")
    inputs.add_argument("--example", help="Named synthetic example from scenario_bank.json")
    parser.add_argument("--provider", choices=["mock", "groq"], default="mock")
    parser.add_argument("--output", type=Path, default=Path("outputs"))
    parser.add_argument("--checkpoint", type=Path, help="Start a resumable review in a new directory")
    args = parser.parse_args()
    try:
        scenario = load_example(args.example) if args.example else CollegeScenario.model_validate_json(args.scenario.read_bytes())
        if args.checkpoint:
            request = {"provider": args.provider, "output": str(args.output.resolve()), "college_scenario": scenario.model_dump()}
            with Checkpoint.open(args.checkpoint, request) as job:
                print(review_scenario(scenario, args.output, args.provider, checkpoint=job))
        else:
            print(review_scenario(scenario, args.output, args.provider))
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"College drill failed: {error}\n")


if __name__ == "__main__":
    main()
