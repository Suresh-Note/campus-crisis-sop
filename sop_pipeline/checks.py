"""Offline acceptance checks shared by the installed CLI and evaluator."""

from .college_manual import build_college_manual
from .providers.mock import MockProvider
from .workflow import DEMO_CASES, read, run, run_manual


def evaluate(case, result):
    retrieved = sorted({
        passage["id"]
        for attempt in result["attempts"]
        for passage in attempt["matches"]
    })
    checks = {
        "chapter": (result["chapter_id"], case.get("expected_chapter", "handoff")),
        "question": (result["scenario"]["question"], case["question"]),
        "retrieved passages": (retrieved, sorted(case["expected_passages"])),
        "published citation": ((result["passage"] or {}).get("id"), case["expected_citation"]),
        "status": (result["status"], case["expected_status"]),
        "retry count": (result["retry_count"], case["expected_retries"]),
        "unresolved questions": (result["unresolved_claims"], case["expected_unresolved"]),
    }
    if "expected_sections" in case:
        checks["section outcomes"] = ({
            title: {
                "status": section["status"],
                "citation": (section["passage"] or {}).get("id"),
                "retries": section["retry_count"],
            }
            for title, section in result["sections"].items()
        }, case["expected_sections"])
    if "expected_attempt_rankings" in case:
        rankings = [[passage["id"] for passage in attempt["matches"]] for attempt in result["attempts"]]
        checks["per-attempt ranking"] = (rankings, case["expected_attempt_rankings"])
    return [
        f"{label}: expected {expected!r}, got {actual!r}"
        for label, (actual, expected) in checks.items()
        if actual != expected
    ]


def load_evaluation_cases():
    cases = read("evaluation/cases.json")
    if sorted(case["case"] for case in cases) != sorted(DEMO_CASES):
        raise ValueError("Evaluation cases must cover every bundled demo exactly once")
    return cases


def preflight():
    cases = load_evaluation_cases()
    provider = MockProvider(read("demo/mock_responses.json"))
    for case in cases:
        errors = evaluate(case, run(provider, case["case"]))
        if errors:
            raise ValueError(f"{case['case']}: " + ", ".join(errors))
    manual = run_manual(provider)
    if manual["status"] != "supported":
        raise ValueError("The bundled full manual contains unresolved sections.")
    college = build_college_manual(provider)
    if not college["unresolved_claims"] or college["audit"]["publication"] != "blocked":
        raise ValueError("The default college manual must expose missing policy and block publication.")
    training = build_college_manual(provider, training_policy=True)
    if training["unresolved_claims"] or training["audit"]["publication"] != "eligible":
        raise ValueError("The complete synthetic policy exercise must pass the college audit.")
    return len(cases)
