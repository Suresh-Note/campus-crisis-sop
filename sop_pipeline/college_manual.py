"""Generate and audit the controlled college manual using the existing review agents."""

from typing import Literal

from .models import Passage, Rubric, Source
from .providers.mock import MockProvider
from .providers.groq import ProviderTimeoutError
from .retrieval import PassageIndex
from .validation import evidence_filter
from .workflow import load_corpus, read, review_section


PLAN = "config/college_manual.json"
CHAPTER_IDS = [f"CH-0{i}" for i in range(1, 6)]
THRESHOLD = 85


class TrainingSource(Source):
    url: Literal["config/synthetic_college_policy.json"]


def manual_inputs(use_training_policy):
    plan = read(PLAN)
    sources, passages = load_corpus(())
    if use_training_policy:
        pack = read("config/synthetic_college_policy.json")
        source = TrainingSource.model_validate(pack["source"])
        sources[source.id] = source
        sections = {row["title"]: row for chapter in plan for row in chapter["sections"]
                    if row.get("institutional")}
        for clause in pack["clauses"]:
            row = sections[clause["section"]]
            row["citation"] = clause["id"]
            passages.append(Passage(id=clause["id"], source_id=source.id, locator=clause["locator"],
                                    excerpt=clause["text"], procedure={"role": clause["role"], "action": clause["text"]}))
    return plan, sources, passages


def build_college_manual(provider, *, checkpoint=None, training_policy=False, generate_only=False):
    plan, sources, passages = manual_inputs(training_policy)
    rows = [row for chapter in plan for row in chapter["sections"]]
    scope = {row["citation"] for row in rows}
    index = PassageIndex([p for p in passages if p.id in scope])
    if isinstance(provider, MockProvider):
        provider = MockProvider({
            row["title"]: {"queries": [row["citation"]], "citation": row["citation"],
                           "supported_reason": "The scoped passage supports the curated action.",
                           "rejected_reason": "The required passage was unavailable."}
            for row in rows if row["citation"]
        })
    rubric = Rubric.model_validate(read("config/rubric.json")).model_dump()
    chapters = []
    gaps = []
    for spec in plan:
        chapter = {key: spec[key] for key in ("title", "objective", "dependencies")}
        sections = {}
        for row in spec["sections"]:
            title = row["title"]
            scenario = {"description": spec["objective"], "question": row["question"],
                        "organization": "Demo Engineering College", "country": "India"}
            section = {"question": row["question"], "status": "unresolved", "passage": None,
                       "source": None, "retry_count": 0, "attempts": []}
            if row["citation"]:
                try:
                    section = review_section(provider, title, chapter, scenario, rubric, row, sources,
                                             index, {row["citation"]}, checkpoint=checkpoint, scope=spec["id"])
                except ProviderTimeoutError:
                    section["failure_code"] = "provider_timeout"
                    section["follow_up"] = ["Retry this section after provider access is restored."]
            elif checkpoint:
                section = checkpoint.section(f"{spec['id']}/{title}", [spec["id"], row], lambda: section)
            sections[title] = section
            if not section["passage"]:
                gaps.append(f"{spec['id']} / {title}: {row['question']}")
        chapters.append({"chapter_id": spec["id"], "chapter": chapter,
                         "scenario": {"description": spec["objective"]}, "sections": sections})
    audit_fields = ({"generation_only": True} if generate_only else
                    {"audit": audit_manual(chapters, training_policy=training_policy)})
    return {"case": "college-manual", "title": "Engineering College Mental Wellness Crisis Response SOP",
            "training_policy": training_policy,
            "scope_description": ("Demo Engineering College, India. Fictional policy DEC-DRILL-1 for synthetic exercises only."
                                  if training_policy else "Demo Engineering College, India. Synthetic staff training manual."),
            "chapters": chapters, **audit_fields, "unresolved_claims": gaps,
            "status": "partially_supported" if gaps and any(s["passage"] for ch in chapters for s in ch["sections"].values())
                      else ("unresolved" if gaps else "supported"),
            "retry_count": sum(s["retry_count"] for ch in chapters for s in ch["sections"].values())}


def audit_manual(chapters, *, training_policy=False):
    """Evaluate the actual section order, accepted actions and current controlled corpus."""
    plan, sources, passages = manual_inputs(training_policy)
    eligible, _ = evidence_filter(passages, sources)
    corpus = {p.id: p for p in eligible}
    by_id = {chapter["chapter_id"]: chapter for chapter in chapters}
    checks = []

    def score(name, weight, outcomes):
        failures = [label for label, passed in outcomes if not passed]
        total = len(outcomes)
        earned = round(weight * (total - len(failures)) / total, 2) if total else 0
        checks.append({"name": name, "weight": weight, "earned": earned,
                       "passed": total - len(failures), "total": total,
                       "failures": failures if total else ["No checks available"]})

    structure = [("Five ordered chapter IDs", [c["chapter_id"] for c in chapters] == CHAPTER_IDS
                  and [c["id"] for c in plan] == CHAPTER_IDS)]
    coverage, citations, governance = [], [], []
    sequences = {}
    for spec in plan:
        key = spec["id"]
        chapter = by_id.get(key, {})
        sections = chapter.get("sections", {})
        rows = {r["title"]: r for r in spec["sections"]}
        structure.append((key + " chapter plan", chapter.get("chapter") ==
                          {k: spec[k] for k in ("title", "objective", "dependencies")}
                          and set(sections) == set(rows)))
        sequences[key] = [rows[t]["step"] for t in sections if t in rows and "step" in rows[t]]
        for title, row in rows.items():
            label = f"{key} / {title}"
            section = sections.get(title, {})
            passage = section.get("passage") or {}
            approved = corpus.get(row["citation"])
            attempts = section.get("attempts") or []
            last = attempts[-1] if attempts else {}
            accepted = (last.get("accepted") is True
                        and last.get("review", {}).get("supported") is True
                        and last.get("citation") == row["citation"]
                        and last.get("claim") == passage.get("excerpt")
                        and last.get("procedure") == passage.get("procedure")
                        and passage in last.get("matches", []))
            valid = bool(approved and approved.procedure and passage == approved.model_dump()
                         and section.get("source") == sources[approved.source_id].model_dump(mode="json", exclude_defaults=True)
                         and section.get("status") == "supported" and accepted)
            coverage.append((label, section.get("question") == row["question"] and bool(section)))
            if passage or row["citation"]:
                citations.append((label, valid))
            # Each local duty, record or approval must have its own authorised source.
            if row.get("institutional", row["citation"] is None):
                governance.append((label, valid and section["source"]["authority"] == "Demo Engineering College"))
    score("Chapter structure and dependencies", 15, structure)
    score("Required section coverage", 10, coverage)
    score("Current evidence and accepted actions", 30, citations)
    score("Campus policy and approval evidence", 25, governance)
    score("Emergency sequence across chapters", 20, [
        ("CH-01 and CH-03 must both place immediate response before referral",
         sequences.get("CH-01") == sequences.get("CH-03") == ["emergency", "referral"])])
    total = round(sum(c["earned"] for c in checks), 2)
    blockers = [item for check in checks for item in check["failures"]]
    return {"score": total, "threshold": THRESHOLD, "checks": checks, "critical_failures": blockers,
            "publication": "eligible" if total >= THRESHOLD and not blockers else "blocked"}
