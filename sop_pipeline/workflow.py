"""Load a demo, coordinate the three agents, and enforce the retry budget."""

import json
import sysconfig
from pathlib import Path

from .agents import evidence, reviewer, writer
from .models import Passage, Review, Rubric, Source
from .providers.base import INSTRUCTIONS, Provider
from .retrieval import PassageIndex
from .validation import evidence_filter, index_unique, resolve_approved_citations, resolve_questions, validate_corpus

DEMO_CASES = (
    "supported",
    "missing_evidence",
    "retry_recovery",
    "missing_plan_contents",
    "full_handoff",
    "confidentiality_supported",
    "confidentiality_missing_evidence",
)
DEMO_CASE_FILE = "demo/handoff_cases.json"

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "data/sources/passages.jsonl").is_file():
    ROOT = Path(sysconfig.get_path("data")) / "share/mental-wellness-sop"


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def read_demo(case):
    cases = read(DEMO_CASE_FILE)
    if case not in cases:
        raise ValueError(f"Missing configuration for demo {case!r}")
    return cases[case]


def load_corpus(excluded_ids, passage_ids=None):
    sources = index_unique(
        Source.model_validate(row) for row in read("data/sources/catalog.json")
    )
    path = ROOT / "data/sources/passages.jsonl"
    passages = [
        Passage.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    validate_corpus(passages, sources)
    known_ids = {passage.id for passage in passages}
    if set(excluded_ids) - known_ids:
        raise ValueError("Unknown passage in demo exclusion list")
    scope = known_ids if passage_ids is None else set(passage_ids)
    if unknown_ids := scope - known_ids:
        raise ValueError(f"Unknown chapter passages: {', '.join(sorted(unknown_ids))}")
    available_ids = scope - set(excluded_ids)
    return sources, [passage for passage in passages if passage.id in available_ids]


def citation_decision(selected, citation, approved_citations, review):
    if selected is None:
        if citation or review.supported:
            return "citation_not_retrieved", "No valid retrieved citation."
        return "no_citation", review.reason
    if selected.procedure is None:
        return "missing_procedure", "The cited passage has no curated procedure."
    if selected.id not in approved_citations:
        return "citation_out_of_scope", f"{selected.id} is outside the approved evidence for this section."
    if not review.supported:
        return "review_rejected", review.reason
    return None, review.reason


def review_attempt(provider, context, index, criteria, approved_citations, sources):
    query = context.get("initial_query") or evidence.choose_query(provider, context)
    matches, withheld = evidence_filter(index.search(query), sources)
    context["matches"] = [passage.model_dump() for passage in matches]

    if matches:
        draft = writer.draft(provider, context)
        selected = next((passage for passage in matches if passage.id == draft["citation"]), None)
        review = reviewer.review(provider, {
            "section": context["section"],
            "chapter": context["chapter"],
            "scenario": context["scenario"],
            "matches": [selected.model_dump()] if selected else [],
            "criteria": criteria,
            **draft,
        })
        rejection, reason = citation_decision(selected, draft["citation"], approved_citations, review)
    else:
        draft = {"claim": None, "citation": None, "procedure": None}
        selected = None
        reason = "The search returned no source passages."
        rejection = "no_search_results"
        if withheld:
            reason = "All retrieved passages were withheld: " + ", ".join(f"{key} ({code})" for key, code in withheld.items())
            rejection = "no_eligible_passages"
        review = Review(supported=False, reason=reason)

    accepted = rejection is None
    attempt = {
        "query": query,
        "matches": context["matches"],
        **draft,
        "review": review.model_dump(),
        "reviewed_by": "agent" if matches else "pipeline",
        "accepted": accepted,
        "reason": reason,
        "rejection_code": rejection,
    }
    if withheld:
        attempt["withheld_passages"] = withheld
    return attempt, selected if accepted else None


def run(provider: Provider, case: str, chapter_id: str | None = None, *, checkpoint=None):
    if case not in DEMO_CASES:
        raise ValueError("Unknown demo case")

    demo = read_demo(case)
    demo_chapter = demo.get("chapter", "handoff")
    if chapter_id is not None and chapter_id != demo_chapter:
        raise ValueError(f"Demo {case!r} belongs to chapter {demo_chapter!r}, got {chapter_id!r}")
    chapters = read("config/chapters.json")
    if demo_chapter not in chapters:
        raise ValueError(f"Unknown chapter {demo_chapter!r} for demo {case!r}")
    chapter = chapters[demo_chapter]
    rubric = Rubric.model_validate(read("config/rubric.json")).model_dump()
    scenarios = read("data/scenarios.json")
    scenario_id = demo.get("scenario")
    if not isinstance(scenario_id, str) or scenario_id not in scenarios:
        raise ValueError(f"Unknown scenario in demo {case!r}")
    scenario = scenarios[scenario_id]
    questions = resolve_questions(chapter, demo, scenario)
    approved_citations = resolve_approved_citations(chapter)
    sources, available = load_corpus(demo["exclude"], chapter["passage_ids"])
    index = PassageIndex(available)
    chapter_context = {"title": chapter["title"], "objective": chapter["objective"]}
    titles = list(questions)
    sections = {}
    for title, question in questions.items():
        section_scenario = {**scenario, "question": question}
        sections[title] = review_section(
            provider, title, chapter_context, section_scenario, rubric, demo, sources, index, approved_citations[title],
            checkpoint=checkpoint, scope=demo_chapter,
        )

    missing = [section["question"] for section in sections.values() if not section["passage"]]
    status = "supported"
    if missing:
        status = "unresolved" if len(missing) == len(sections) else "partially_supported"
    primary = sections[titles[0]]
    return {
        "chapter_id": demo_chapter,
        "scenario_id": scenario_id,
        "rubric": rubric,
        "chapter": {**chapter, "required_sections": titles},
        "scenario": scenario,
        "case": case,
        "status": status,
        "sections": sections,
        "attempts": [attempt for section in sections.values() for attempt in section["attempts"]],
        "retry_count": sum(section["retry_count"] for section in sections.values()),
        "unresolved_claims": missing,
        "passage": primary["passage"],
        "source": primary["source"],
    }


def run_manual(provider: Provider, *, checkpoint=None):
    chapters = read("config/chapters.json")
    if not chapters:
        raise ValueError("Configure at least one chapter.")
    results = []
    for chapter_id, chapter in chapters.items():
        case = chapter["manual_case"]
        demo = read_demo(case) if case in DEMO_CASES else {}
        if not demo or demo.get("exclude") or "sections" in demo or "initial_query" in demo:
            raise ValueError(f"Manual case for {chapter_id!r} must cover the entire chapter and corpus.")
        results.append(run(provider, case, chapter_id, checkpoint=checkpoint))

    statuses = {result["status"] for result in results}
    status = results[0]["status"] if len(statuses) == 1 else "partially_supported"
    return {
        "case": "complete-manual",
        "status": status,
        "title": "Mental Wellness Crisis Response SOP",
        "chapters": results,
        "retry_count": sum(result["retry_count"] for result in results),
        "unresolved_claims": [question for result in results for question in result["unresolved_claims"]],
    }


def review_section(provider, title, chapter, scenario, rubric, demo, sources, index, approved_citations,
                   *, checkpoint=None, scope=None):
    def generate():
        return _review_section(provider, title, chapter, scenario, rubric, demo, sources, index, approved_citations)

    if checkpoint is None:
        return generate()
    approved = [
        (passage.model_dump(), sources[passage.source_id].model_dump(mode="json", exclude_defaults=True))
        for passage_id in sorted(approved_citations)
        if (passage := index.passages.get(passage_id)) is not None
    ]
    inputs = [type(provider).__name__, getattr(provider, "model", None),
              getattr(provider, "fixtures", {}).get(title), INSTRUCTIONS, title, chapter,
              scenario, rubric, demo, sorted(approved_citations), approved]

    def evidence_is_current(result):
        for attempt in result["attempts"]:
            matches, withheld = evidence_filter(index.search(attempt["query"]), sources)
            if [passage.model_dump() for passage in matches] != attempt["matches"]:
                return False
            if withheld != attempt.get("withheld_passages", {}):
                return False
        return True

    return checkpoint.section(f"{scope}/{title}", inputs, generate, evidence_is_current=evidence_is_current)


def _review_section(provider, title, chapter, scenario, rubric, demo, sources, index, approved_citations):
    history = []
    accepted = None
    for _ in range(1 + rubric["max_retries"]):
        context = {"section": title, "chapter": chapter, "scenario": scenario, "history": list(history)}
        if not history and "initial_query" in demo:
            context["initial_query"] = demo["initial_query"]
        attempt, accepted = review_attempt(provider, context, index, rubric["criteria"], approved_citations, sources)
        attempt["section"] = title
        history.append(attempt)
        if accepted:
            break

    return {
        "question": scenario["question"],
        "status": "supported" if accepted else "unresolved",
        "attempts": history,
        "retry_count": len(history) - 1,
        "passage": accepted.model_dump() if accepted else None,
        "source": sources[accepted.source_id].model_dump(mode="json", exclude_defaults=True) if accepted else None,
    }
