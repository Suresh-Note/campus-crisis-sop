# Operator manual

## Setup and use

Follow the [README quick start](../README.md#quick-start-on-windows). Run `python -m sop_pipeline --all-chapters` with the project environment active. Each execution creates a unique subfolder in `outputs/`. Use `--output PATH` to choose a different parent folder.

For a live run, set `GROQ_API_KEY` in the project root’s `.env` file, creating the file if needed. Then run `python -m sop_pipeline --provider groq --all-chapters`. The model defaults to `openai/gpt-oss-120b`. Set `GROQ_MODEL` to a Groq model available to your account that supports strict structured outputs. Mock mode uses local files and can run offline after installation.

## Read the four outputs

| File | What to look for |
| --- | --- |
| `sop_manual.md` | Draft steps with responsible roles, source links, and unresolved sections. |
| `references.md` | Issuing authority, title, date, jurisdiction, exact locator, and source URL for each accepted citation. |
| `evidence_report.md` | Search queries, retrieved passages, proposed actions, decisions, and reasons per attempt. |
| `review_summary.json` | Provider and model, per-section verdicts, retry counts, unresolved questions, and report checksums. |

Review the draft and the cited provisions in the context of the intended service before any operational use. For an unresolved section, record the gap and refer it to the service owner for an authoritative source and review. Keep examples synthetic.

## Use the Streamlit dashboard

With the project environment active, run `python -m streamlit run app.py` from the project folder. Open [http://127.0.0.1:8501](http://127.0.0.1:8501). Select a scenario type. In **Synthetic scenario**, choose a saved example or paste a fictional question and press **Enter**. Choose **Write my own synthetic scenario** to use the multiline editor. **Mock** previews the local draft. **Run review** saves the review using Mock or **Groq (LLM)**. Groq requires a configured key for model-backed reviews. **Open Items** shows the questions that need human review. Use **Saved runs** in the header to reopen verified reports or access the **SOP workspace**.

Open the **SOP workspace** to choose a provider and case under **Run settings**. Use **Evidence** to inspect or filter search attempts and **References** to open a cited source. Each report tab has a download button.

Open **Recent runs** to revisit verified reports. The CLI and dashboard save the archive in `runs.sqlite3` beside `app.py`, with individual report folders under `outputs/`. Saved runs imports older report folders that pass checksum verification. You can open an archived run after moving its export folder elsewhere. When the folder is present, the app compares its files with the archived copy. The scenario and source files remain in `data/` and `demo/`.

For the synthetic college drill, select **College scenario** under **Run settings**. Use the supplied example or type a fictional scenario that matches the selected case. Click **Run college drill**. The SOP tab shows cited actions and open items. The Evidence tab lists the searches that ran. The run log retains the synthetic input for review.

From PowerShell, the same drill runs with `python -m demo.college_crisis.main --scenario demo/college_crisis/test_cases/unsupported_claim.json --provider mock`. Substitute another filename from that folder to test a different outcome. Use `--provider groq` for a hosted run on a case with source-backed sections.

Groq uses the same settings as the CLI. Set the key in your local environment or `.env` file. If port 8501 is busy, run `python -m streamlit run app.py --server.port 8502` and open the address printed in PowerShell.

## Reproduce an outcome

For Demo Engineering College, open **Open SOP workspace → College scenario** to choose among 12 procedure and review types. For more examples, `demo/college_crisis/scenario_bank.json` contains six different inputs per type. Run one with `python -m demo.college_crisis.main --example friend_report-2 --provider mock`. Each entry supplies the scenario type explicitly. An optional `reported_gap` identifies a detail that the draft should ask campus staff to confirm.

| Case | Expected result |
| --- | --- |
| `supported` | Discharge-planning applicability is supported on the first search. |
| `missing_evidence` | A related passage is rejected and applicability stays unresolved. |
| `retry_recovery` | A refined query finds the passage that the first search missed. |
| `full_handoff` | Both discharge-planning sections have citations. |
| `missing_plan_contents` | Applicability is supported and plan contents are unresolved. |
| `confidentiality_supported` | The confidentiality step has a citation. |
| `confidentiality_missing_evidence` | The confidentiality question remains unresolved. |

Run a case with `python -m sop_pipeline --case NAME`. An unresolved verdict can be an expected test result. Provider errors stop the run before export with a nonzero exit code.

## Resume and repair a review

Start a review with a new checkpoint directory. If the run is interrupted, resume using the same directory. To review a specific section again, pass its chapter ID and exact section title.

```powershell
python -m sop_pipeline --provider mock --all-chapters --checkpoint .checkpoints/manual
python -m sop_pipeline resume .checkpoints/manual
python -m sop_pipeline repair .checkpoints/manual --section "CH-01/Immediate danger"
```

The campus CLI also accepts `--checkpoint`. For example, run `python -m demo.college_crisis.main --scenario demo/college_crisis/test_cases/privacy_request.json --checkpoint .checkpoints/privacy`. Use `python -m sop_pipeline resume .checkpoints/privacy` or target `college_crisis/Explain privacy` with the repair command.

Resume skips completed sections whose inputs and evidence still match. Changed evidence triggers fresh review of affected sections. A section interrupted during a provider call starts again from its first attempt. Resume with unchanged results returns the same export, and repair writes a new report bundle while retaining the earlier one. Keep the checkpoint directory with the corresponding project files.

Run `python -m sop_pipeline preflight` to exercise the offline cases and full manual. To verify saved reports, use the folder path printed by a generation command such as `python -m sop_pipeline --all-chapters`. Pass that path to `python -m sop_pipeline verify RUN_DIRECTORY` to compare the three Markdown files with their stored checksums. Retain a separate copy of the review summary if you use it to verify a backup.

## College manual and publication

### Operating scope

Use the application locally with fictional scenarios for staff exercises and SOP drafting.
The scenario type selected by the operator determines which procedure is reviewed. A supported
section means that its curated action passed the configured evidence checks. The tool does
not assess an individual's risk or contact campus responders. Groq receives scenario context
and retrieved text, and the local report archive retains the submitted scenario.

Before institutional use, the campus service owner must verify the contacts, handoff duties,
records access rules and approvals used in its own manual. A successful exercise with the
fictional training policy authorises only that exercise. Shared operation with real records
would also require an identified operator for access control, retention, backups and recovery,
and approval for any data sent to a model provider.

For generation only, run `python -m sop_pipeline --provider mock --all-chapters --generate-only`.
Each section still requires evidence review. The command saves a draft and defers the whole-manual
audit. Run `python -m sop_pipeline audit RUN_DIRECTORY` on the printed directory to inspect the
current audit. This read-only command leaves the saved draft intact.

If a provider request times out after its retries during college manual generation, the affected
section remains unresolved. Other sections continue. The evidence report records
`provider_timeout`. Resume a checkpoint to retry failed sections and reuse completed work.

Run `python -m sop_pipeline --all-chapters` or select **Full manual** in the SOP workspace. CH-01 covers intake, CH-02 campus handoff, CH-03 scenario procedures, CH-04 records and follow-up, and CH-05 controlled references and approval. The chapter plan and dependency order are in `config/college_manual.json`.

Open `evidence_report.md` for each weighted check and its failures. The same audit is stored in `review_summary.json`. To audit a saved college run against the current plan and corpus, use `python -m sop_pipeline audit RUN_DIRECTORY`. To request a local synthetic-training release, run `python -m sop_pipeline --all-chapters --publish`. A blocked request saves the draft and returns exit code 2. Audit-only also returns 2 for a block. Success returns 0 and a processing error returns 1. The CLI uses exit code 2 for malformed arguments as well.

The five checks give 15 points for chapter structure and dependencies, 10 for required section coverage, 30 for current citations and accepted actions, 25 for institutional policy and approval, and 20 for emergency step order. Each check earns its weight multiplied by the fraction of passing items. Publication requires at least 85 points and zero critical failures. All failures in this initial rubric are critical. The sequence check compares the order of the emergency and referral steps in CH-01 and CH-03. Other free-text contradictions require human review.

Five institutional questions intentionally remain open in the demo. To resolve one, register the institution's authorised source and its exact clause in the source catalogue and passages, set the section's citation in the plan, retain its institutional flag and run the review again. The CH-05 approval must have its own supporting record. Only an eligible run explicitly requested for publication is marked published for synthetic training.
