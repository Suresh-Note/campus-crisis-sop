"""Exercise the Streamlit run form and report bundle with no live credentials."""

from pathlib import Path

import pytest

from sop_pipeline import cli
from sop_pipeline.export import verify_reports
from demo.college_crisis import main as college

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = Path(__file__).resolve().parents[1] / "app.py"
REPORTS = {"sop_manual.md", "evidence_report.md", "references.md", "review_summary.json"}


def open_workspace():
    dashboard = AppTest.from_file(APP, default_timeout=20)
    dashboard.query_params["view"] = "workspace"
    return dashboard.run()


def test_campus_review_saves_verified_draft(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    dashboard = AppTest.from_file(APP, default_timeout=20).run()
    assert not dashboard.exception
    assert dashboard.selectbox(key="campus_provider").value == "mock"
    assert dashboard.selectbox(key="campus_kind").value == "privacy_request"
    assert [tab.label for tab in dashboard.tabs] == ["SOP Draft", "Evidence", "Open Items (1)"]
    assert any("who is authorised to read the log" in item.value for item in dashboard.markdown)
    assert not (tmp_path / "outputs").exists()

    dashboard.button(key="campus_run").click().run()
    assert not dashboard.exception and not dashboard.error
    result = dashboard.session_state["campus_review_result"]
    assert result["provider"] == "mock"
    assert result["status"] == "partially_supported"
    assert result["sections"]["Explain privacy"]["passage"]["id"] == "WHO-PFA-PRIVACY"
    assert result["sections"]["Campus disclosure policy"]["status"] == "unresolved"
    verify_reports(tmp_path / "outputs" / result["run_id"])
    dashboard.selectbox(key="campus_kind").set_value("exam_distress").run()
    dashboard.selectbox(key="campus_example_exam_distress").set_value(college.load_example("exam_distress-2").situation).run()
    assert "Draft saved" not in " ".join(item.value for item in dashboard.markdown)
    dashboard.button(key="campus_run").click().run()
    assert dashboard.session_state["campus_review_result"]["scenario"]["situation"] == college.load_example("exam_distress-2").situation

    saved = AppTest.from_file(APP, default_timeout=20)
    saved.query_params["view"] = "saved"
    saved.run()
    saved.selectbox(key="saved_run").set_value(result["run_id"])
    saved.button(key="open_saved_run").click().run()
    assert not saved.exception
    assert saved.session_state["latest_run"][0]["run_id"] == result["run_id"]


def test_campus_accepts_custom_synthetic_question(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    dashboard = AppTest.from_file(APP, default_timeout=20).run()
    question = "I spoke to my warden privately. Can other residents or faculty read what was written in the hostel log?"
    selector = dashboard.selectbox(key="campus_example_privacy_request")
    assert selector.proto.accept_new_options
    selector.set_value("Write my own synthetic scenario").run()
    assert dashboard.button(key="campus_run").proto.disabled
    dashboard.text_area(key="campus_custom_privacy_request").set_value(question).run()
    assert not dashboard.button(key="campus_run").proto.disabled
    assert not (tmp_path / "outputs").exists()
    dashboard.button(key="campus_run").click().run()

    assert not dashboard.exception and not dashboard.error
    result = dashboard.session_state["campus_review_result"]
    assert result["scenario"]["situation"] == question
    assert result["sections"]["Campus disclosure policy"]["status"] == "unresolved"
    verify_reports(tmp_path / "outputs" / result["run_id"])


def test_campus_groq_is_used_only_when_submitted(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    called = []

    def missing_key(env_path):
        called.append(env_path)
        raise ValueError("Set GROQ_API_KEY for the Groq provider.")

    monkeypatch.setattr(college, "GroqProvider", missing_key)
    dashboard = AppTest.from_file(APP, default_timeout=20).run()
    dashboard.selectbox(key="campus_provider").set_value("groq").run()
    assert not called
    dashboard.button(key="campus_run").click().run()
    assert len(called) == 1
    assert not dashboard.exception
    assert "Set GROQ_API_KEY" in dashboard.error[0].value
    assert not (tmp_path / "outputs").exists()


@pytest.mark.parametrize(
    ("scope", "verdict", "retries", "expected_support"),
    [
        ("college-manual", "partially_supported", 0, "10/15"),
        ("retry_recovery", "supported", 1, "1/1"),
        ("missing_evidence", "unresolved", 1, "0/1"),
        ("confidentiality_missing_evidence", "unresolved", 1, "0/1"),
    ],
)
def test_dashboard_runs_pipeline_and_downloads_verified_reports(
    scope, verdict, retries, expected_support, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    dashboard = open_workspace()
    assert not dashboard.exception
    assert not (tmp_path / "outputs").exists()

    dashboard.selectbox(key="case").set_value(scope)
    dashboard.form_submit_button[0].click().run()

    assert not dashboard.exception
    assert not dashboard.error
    result, reports = dashboard.session_state["latest_run"]
    assert result["case"] == scope
    assert result["provider"] == "mock"
    assert result["status"] == verdict
    assert result["retry_count"] == retries
    assert dashboard.metric[0].value == expected_support
    if scope == "confidentiality_missing_evidence":
        captions = [item.value for item in dashboard.caption]
        assert captions.count("The pipeline handled this attempt without calling the reviewer.") == 2
        assert "Reviewer feedback" not in captions
    assert len(dashboard.get("download_button")) == len(REPORTS)
    assert reports.keys() == REPORTS
    directory = tmp_path / "outputs" / result["run_id"]
    assert all((directory / name).read_bytes() == content for name, content in reports.items())
    verify_reports(directory)

    dashboard.run()
    assert not dashboard.exception
    assert set((tmp_path / "outputs").iterdir()) == {directory}
    assert (tmp_path / "runs.sqlite3").is_file()


def test_dashboard_groq_requires_credentials_only_when_run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    dashboard = open_workspace()
    assert not dashboard.exception
    assert not dashboard.error

    dashboard.radio(key="provider").set_value("Groq")
    dashboard.form_submit_button[0].click().run()

    assert not dashboard.exception
    assert "Set GROQ_API_KEY" in dashboard.error[0].value
    assert not (tmp_path / "outputs").exists()


def test_quick_retry_can_filter_attempts_and_reopen_saved_reports(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    dashboard = open_workspace()
    dashboard.button(key="quick_retry_recovery").click().run()
    assert not dashboard.exception
    result, _ = dashboard.session_state["latest_run"]
    assert result["case"] == "retry_recovery"
    assert result["retry_count"] == 1

    dashboard.segmented_control(key="attempt_verdict").set_value("Rejected").run()
    assert not dashboard.exception
    attempts = [item.proto.label for item in dashboard.expander if item.proto.label.startswith("Attempt")]
    assert attempts == ["Attempt 1 · Rejected"]
    first = result["attempts"][0]
    assert first["reason"] != first["review"]["reason"]
    assert [item.value for item in dashboard.text] == [first["reason"], first["review"]["reason"]]

    reopened = open_workspace()
    reopened.selectbox(key="saved_run").set_value(result["run_id"])
    reopened.button(key="open_saved_run").click().run()
    assert not reopened.exception
    assert reopened.session_state["latest_run"][0]["run_id"] == result["run_id"]
    directory = tmp_path / "outputs" / result["run_id"]
    assert set((tmp_path / "outputs").iterdir()) == {directory}
    assert (tmp_path / "runs.sqlite3").is_file()

    (directory / "evidence_report.md").write_text("Updated outside the pipeline.", encoding="utf-8")
    reopened.button(key="open_saved_run").click().run()
    assert "failed verification" in reopened.error[0].value
