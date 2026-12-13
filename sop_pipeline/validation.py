"""Validate the source corpus and resolve section questions before review."""

import re

PLACEHOLDER = re.compile(
    r"\b(?:TBD|TODO|TBC)\b|\{\{[^}]*\}\}|\[(?:insert|placeholder|fill in)\b",
    re.IGNORECASE,
)
INSTRUCTION_LIKE = re.compile(
    r"\b(?:ignore|disregard|override)\s+(?:(?:all|the|any|your)\s+)*"
    r"(?:previous|prior|system|developer)\s+(?:instructions?|prompts?|messages?)\b",
    re.IGNORECASE,
)


def evidence_filter(matches, sources):
    """Keep flagged passages out of model context and record why they were withheld."""
    eligible, withheld = [], {}
    for passage in matches:
        procedure = passage.procedure
        action_text = f"{procedure.role} {procedure.action}" if procedure else ""
        if sources[passage.source_id].status == "superseded":
            withheld[passage.id] = "superseded_source"
        elif INSTRUCTION_LIKE.search(f"{passage.excerpt} {passage.locator} {action_text}"):
            withheld[passage.id] = "instruction_like_passage"
        elif PLACEHOLDER.search(action_text):
            withheld[passage.id] = "unresolved_placeholder"
        else:
            eligible.append(passage)
    return eligible, withheld

def unique_strings(value, field, item_name):
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a nonempty list of {item_name}s")
    if any(not isinstance(title, str) or not title.strip() for title in value):
        raise ValueError(f"{field} contains an invalid {item_name}")
    if len(set(value)) != len(value):
        raise ValueError(f"{field} contains duplicate {item_name}s")
    return value


def resolve_questions(chapter, demo, scenario):
    """Resolve the entire requested scope before spending any provider calls."""
    required = unique_strings(chapter.get("required_sections"), "chapter.required_sections", "section name")
    selected = unique_strings(demo.get("sections", required), "demo.sections", "section name")
    questions = scenario.get("section_questions", {})
    if not isinstance(questions, dict):
        raise ValueError("scenario.section_questions must be an object")

    resolved = {}
    for title in selected:
        if title not in required:
            raise ValueError(f"Unknown demo section {title!r}; expected one of {required}")
        question = questions.get(title)
        if title == required[0] and title not in questions:
            question = scenario.get("question")
        if not isinstance(question, str) or not question.strip():
            raise ValueError(f"Missing scenario question for section {title!r}")
        resolved[title] = question
    return resolved


def resolve_approved_citations(chapter) -> dict[str, set[str]]:
    required = unique_strings(chapter.get("required_sections"), "chapter.required_sections", "section name")
    passage_ids = set(unique_strings(chapter.get("passage_ids"), "chapter.passage_ids", "passage ID"))
    approved = chapter.get("section_citations")
    if not isinstance(approved, dict) or set(approved) != set(required):
        raise ValueError("chapter.section_citations must cover every required section exactly once")

    sections = {}
    for title in required:
        identifiers = set(unique_strings(approved[title], f"chapter.section_citations.{title}", "passage ID"))
        unknown = identifiers - passage_ids
        if unknown:
            raise ValueError(f"Section {title!r} approves passages outside its chapter: {', '.join(sorted(unknown))}")
        sections[title] = identifiers
    return sections


def index_unique(records):
    indexed = {}
    for record in records:
        if record.id in indexed:
            raise ValueError(f"Duplicate record ID: {record.id}")
        indexed[record.id] = record
    return indexed


def validate_corpus(passages, sources):
    index_unique(passages)
    for passage in passages:
        if passage.source_id not in sources:
            raise ValueError(f"Unknown source for {passage.id}")
