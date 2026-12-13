import json

import pytest

from sop_pipeline import cli, college_manual as manual
from sop_pipeline.export import export, verify_reports
from sop_pipeline.models import Source
from sop_pipeline.providers.mock import MockProvider


def test_deferred_audit_and_resume(tmp_path, monkeypatch):
    job = tmp_path / "job"
    output = tmp_path / "reports"
    with monkeypatch.context() as patch:
        def unexpected_audit(*args, **kwargs):
            pytest.fail("Generation-only performed a whole-manual audit")
        patch.setattr(manual, "audit_manual", unexpected_audit)
        cli.main(["--generate-only", "--all-chapters", "--checkpoint", str(job), "--output", str(output)])
        cli.main(["resume", str(job)])
    directory, = (p for p in output.iterdir() if p.is_dir())
    result = json.loads((directory / "review_summary.json").read_bytes())
    assert result["document_state"] == "draft" and "audit" not in result
    with pytest.raises(SystemExit) as blocked:
        cli.main(["audit", str(directory)])
    assert blocked.value.code == 2


def test_rejected_review_cannot_pass_publication_audit():
    result = manual.build_college_manual(MockProvider({}), training_policy=True)
    section = next(iter(result["chapters"][0]["sections"].values()))
    section["attempts"][-1]["review"]["supported"] = False
    assert manual.audit_manual(result["chapters"], training_policy=True)["publication"] == "blocked"


def test_full_manual_continues_after_section_timeout(monkeypatch):
    review = manual.review_section
    def interrupt(provider, title, *args, **kwargs):
        if title == "Immediate danger":
            raise manual.ProviderTimeoutError("Mock timeout")
        return review(provider, title, *args, **kwargs)
    monkeypatch.setattr(manual, "review_section", interrupt)
    result = manual.build_college_manual(MockProvider({}), training_policy=True)
    assert result["chapters"][0]["sections"]["Immediate danger"]["failure_code"] == "provider_timeout"
    assert result["chapters"][-1]["sections"]["Policy register and authorisation"]["status"] == "supported"
    assert result["audit"]["publication"] == "blocked"


def test_default_draft_and_blocked_release(tmp_path):
    args = ["--all-chapters", "--output", str(tmp_path)]
    cli.main(args)
    with pytest.raises(SystemExit) as blocked:
        cli.main([*args, "--publish"])
    assert blocked.value.code == 2
    for directory in (p for p in tmp_path.iterdir() if p.is_dir()):
        verify_reports(directory)
        summary = json.loads((directory / "review_summary.json").read_bytes())
        assert [c["chapter_id"] for c in summary["chapters"]] == manual.CHAPTER_IDS
        assert summary["document_state"] == "draft"
        assert summary["audit"]["score"] == 75
        assert len(summary["audit"]["critical_failures"]) == 5
        assert "Publication blocked" in (directory / "sop_manual.md").read_text(encoding="utf8")
        with pytest.raises(SystemExit) as audit:
            cli.main(["audit", str(directory)])
        assert audit.value.code == 2


def test_high_score_cannot_override_critical_failure(tmp_path, monkeypatch):
    # Supply artificial institutional sources in memory for the release-path test only.
    plan = manual.read(manual.PLAN)
    original_read = manual.read
    sources, passages = manual.load_corpus(())
    source = Source(id="TEST-POLICY", authority="Demo Engineering College", title="Test policy",
                    date="2026-01-01", jurisdiction="Demo college", url="https://example.org/test")
    sources[source.id] = source
    for ch in plan:
        for i, row in enumerate(ch["sections"]):
            if row.get("institutional"):
                pid = f"TEST-{ch['id']}-{i}"
                row["citation"] = pid
                passages.append(passages[0].model_copy(update={
                    "id": pid, "source_id": source.id, "excerpt": row["title"],
                    "locator": f"Test clause {pid}",
                    "procedure": passages[0].procedure.model_copy(update={
                        "role": "Synthetic reviewer", "action": f"Demonstrate {row['title']}."})}))
    monkeypatch.setattr(manual, "read", lambda path: plan if path == manual.PLAN else original_read(path))
    monkeypatch.setattr(manual, "load_corpus", lambda *args: (sources, passages))
    result = manual.build_college_manual(MockProvider({}))
    result.update(provider="mock", publication_requested=True)
    assert result["audit"]["score"] == 100
    directory = export(result, tmp_path)
    assert json.loads((directory / "review_summary.json").read_bytes())["document_state"] == "published"

    # A reordered scenario must disagree with CH-01 even though every citation passes.
    third = result["chapters"][2]["sections"]
    first = next(iter(third))
    third[first] = third.pop(first)
    audit = manual.audit_manual(result["chapters"])
    assert audit["checks"][-1]["earned"] == 0
    assert audit["publication"] == "blocked"
    result["chapters"][2]["sections"] = {first: third[first], **third}

    # One missing campus approval can leave the score above 85. The old 100-point
    # audit still present in result must never authorise export.
    last = result["chapters"][-1]["sections"]["Policy register and authorisation"]
    last.update(passage=None, source=None, status="unresolved")
    directory = export(result, tmp_path)
    summary = json.loads((directory / "review_summary.json").read_bytes())
    assert summary["audit"]["score"] > manual.THRESHOLD
    assert summary["audit"]["publication"] == "blocked"
    assert summary["document_state"] == "draft"


def test_training_policy_profile_round_trip(tmp_path):
    cli.main(["--all-chapters", "--training-policy", "--output", str(tmp_path)])
    directory, = [p for p in tmp_path.iterdir() if p.is_dir()]
    saved = json.loads((directory / "review_summary.json").read_bytes())
    assert saved["document_state"] == "draft"
    assert saved["audit"]["score"] == 100
    assert saved["audit"]["publication"] == "eligible"
    assert not saved["unresolved_claims"]
    cli.main(["audit", str(directory)])
    assert manual.audit_manual(saved["chapters"])["publication"] == "blocked"
    references = (directory / "references.md").read_text(encoding="utf8")
    assert "Fictional exercise policy DEC-DRILL-1" in references
    assert "Training edition 1, clause 5" in references
