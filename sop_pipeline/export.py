"""Render a completed run and publish all four reports together."""

import json
import hashlib
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from shutil import rmtree
from tempfile import mkdtemp
from urllib.parse import quote
from uuid import uuid4

from .run_store import archive_bundle, database, database_path, read_bundle, verify_bundle


def render_manual(result):
    complete = "chapters" in result
    chapters = result["chapters"] if complete else [result]
    title = result["title"] if complete else result["chapter"]["title"]
    lines = [
        f"# {title}",
        "Published for synthetic training" if result.get("document_state") == "published" else "Draft for human review",
        f"Evidence status: {result['status']}",
        "Scope: " + result.get("scope_description", "synthetic scenarios for care handoffs at mental health establishments in India."),
        "Refer unresolved sections to the service owner for an authoritative source and review.",
    ]
    for chapter in chapters:
        if complete:
            lines.append(f"## {chapter['chapter']['title']}")
        if result.get("case") == "college-manual":
            deps = ", ".join(chapter["chapter"]["dependencies"]) or "None"
            lines.append(f"{chapter['chapter_id']} · Depends on {deps}")
            if chapter["chapter_id"] == "CH-05":
                lines.append("Use the [controlled references register](references.md) to locate each accepted passage.")
        lines.append(chapter["scenario"]["description"])
        for section_number, (section_title, section) in enumerate(chapter["sections"].items(), 1):
            level = "###" if complete else "##"
            lines.extend([f"{level} {section_title}", section["question"]])
            passage = section["passage"]
            if not passage:
                if section.get("staff_response"):
                    lines.append(f"**Staff response:** “{section['staff_response']}”")
                lines.append("Unresolved. Supporting evidence is required.")
                if section.get("follow_up"):
                    lines.append("**Reviewer follow-up**")
                    lines.append("\n".join(f"{n}. {step}" for n, step in enumerate(section["follow_up"], 1)))
                continue
            procedure = passage["procedure"]
            passage_id = passage["id"]
            anchor = quote(f"passage-{passage_id}", safe="")
            reference = f"[{passage_id}](references.md#{anchor})"
            lines.extend([
                f"{section_number}. **{procedure['role']}.** {procedure['action']} {reference}",
                f"> {passage['excerpt']}",
            ])
    if result.get("audit"):
        lines.append(f"Audit {result['audit']['score']}/100. Publication {result['audit']['publication']}.")
    if result.get("scope_description"):
        lines.append("## Review result")
        if result.get("document_state") != "published":
            lines.append("Needs human review before use.")
        lines.extend(f"- Open item: {question}" for question in result["unresolved_claims"])
    return "\n\n".join(lines) + "\n"


def render_references(result):
    references = {}
    chapters = result.get("chapters", [result])
    for section in (section for chapter in chapters for section in chapter["sections"].values()):
        passage = section["passage"]
        if not passage:
            continue
        source = section["source"]
        passage_id = passage["id"]
        anchor = escape(f"passage-{passage_id}", quote=True)
        source_link = (f"Bundled fictional policy: `{source['url']}`\n\n> {passage['excerpt']}"
                       if source["id"] == "DEC-DRILL" else f"[Source]({source['url']})")
        references[passage_id] = (
            f'<a name="{anchor}"></a>\n\n'
            f"## {passage_id}\n\n"
            f"{source['authority']}. {source['title']}. "
            f"{source['date']}. {source['jurisdiction']}. {passage['locator']}. "
            f"{source_link}"
        )
    reference = "\n\n".join(references.values()) or "No passage was accepted."
    return f"# References\n\n{reference}\n"


def render_evidence(result):
    lines = ["# Evidence report", "", f"Status: {result['status']}"]
    if audit := result.get("audit"):
        lines.extend(["", f"## Publication audit · {audit['score']}/100", "",
                      f"Publication {audit['publication']}. Threshold {audit['threshold']}/100."])
        for check in audit["checks"]:
            lines.append(f"- {check['name']}: {check['earned']}/{check['weight']}")
            lines.extend(f"  - Critical failure: {reason}" for reason in check["failures"])
    if result.get("review_decision"):
        lines.extend(["", f"Review decision: {result['review_decision']}"])
    complete = "chapters" in result
    for chapter in result.get("chapters", [result]):
        if complete:
            lines.extend(["", f"## {chapter['chapter']['title']}"])
        section_level = "###" if complete else "##"
        attempt_level = "####" if complete else "###"
        for title, section in chapter["sections"].items():
            lines.extend([
                "",
                f"{section_level} {title}",
                "",
                section["question"],
                "",
                f"- Status: {section['status']}",
                f"- Retries: {section['retry_count']}",
            ])
            for number, attempt in enumerate(section["attempts"], 1):
                lines.extend(render_attempt(number, attempt, attempt_level))
            if section.get("failure_code"):
                lines.append(f"- Processing failure: {section['failure_code']}")
    return "\n".join(lines) + "\n"


def render_attempt(number, attempt, level):
    lines = ["", f"{level} Attempt {number}", "", f"Query: {attempt['query']}", ""]
    if attempt["matches"]:
        lines.append("Retrieved passages")
        lines.append("")
        for passage in attempt["matches"]:
            lines.append(
                f"- {passage['id']} | {passage['source_id']} | "
                f"{passage['locator']} | {passage['excerpt']}"
            )
    elif attempt.get("withheld_passages"):
        lines.append("No eligible passages were retrieved.")
    else:
        lines.append("No passages retrieved.")
    if attempt.get("withheld_passages"):
        lines.extend([
            "", "Withheld passages", "",
            *(f"- {passage_id}: {reason}" for passage_id, reason in attempt["withheld_passages"].items()),
        ])
    decision = "Accepted" if attempt["accepted"] else "Rejected"
    procedure = attempt["procedure"]
    lines.extend([
        "",
        f"- Source excerpt: {attempt['claim'] or 'None'}",
        f"- Proposed action: {procedure['action'] if procedure else 'None'}",
        f"- Proposed citation: {attempt['citation'] or 'None'}",
        f"- Workflow decision: {decision}",
        f"- Reason: {attempt['reason']}",
    ])
    if attempt.get("reviewed_by") == "agent" and attempt["review"]["reason"] != attempt["reason"]:
        lines.append(f"- Reviewer feedback: {attempt['review']['reason']}")
    return lines


def verify_reports(directory: Path) -> None:
    """Check the three exported documents against a retained review summary."""
    verify_bundle(read_bundle(directory))


def export(result, output: Path, *, run_id=None) -> Path:
    state = "draft"
    if result.get("generation_only") and result.get("publication_requested"):
        raise ValueError("Generation-only drafts require an audit before publication")
    if result.get("case") == "college-manual" and not result.get("generation_only"):
        from .college_manual import audit_manual
        result = {**result, "audit": audit_manual(result["chapters"], training_policy=result.get("training_policy", False))}
        if result.get("publication_requested") and result["audit"]["publication"] == "eligible":
            state = "published"
    checkpoint_id = run_id
    run_id = run_id or f"{result['case']}-{uuid4().hex}"
    target = output / run_id
    if target.exists():
        bundle = read_bundle(target)
        summary = verify_bundle(bundle)
        if summary.get("run_id") != run_id or any(summary.get(k) != v for k, v in result.items()):
            raise ValueError("Existing report does not match checkpoint")
        with database(output) as connection:
            archive_bundle(connection, run_id, bundle)
        return target
    created_at = datetime.now(timezone.utc).isoformat()
    if checkpoint_id and database_path(output).is_file():
        with database(output) as connection:
            row = connection.execute("SELECT created_at FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row:
                created_at = row["created_at"]
    result = {
        **result,
        "report_schema_version": 1,
        "run_id": run_id,
        "created_at": created_at,
        "document_state": state,
    }
    files = {
        "sop_manual.md": render_manual(result),
        "references.md": render_references(result),
        "evidence_report.md": render_evidence(result),
    }
    result["report_sha256"] = {
        name: hashlib.sha256(content.encode("utf-8")).hexdigest()
        for name, content in files.items()
    }
    files["review_summary.json"] = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    output.mkdir(parents=True, exist_ok=True)
    stage = Path(mkdtemp(prefix=run_id + "-", suffix=".partial", dir=output))
    try:
        for name, content in files.items():
            (stage / name).write_bytes(content.encode("utf-8"))
        with database(output) as connection:
            archive_bundle(connection, run_id, read_bundle(stage))
            stage.rename(target)
    finally:
        if stage.exists():
            rmtree(stage)
    return target
