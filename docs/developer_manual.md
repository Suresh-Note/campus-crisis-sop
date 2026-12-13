# Developer manual

## Modules

`cli.py` selects mock or Groq and chooses a specific demo or the full manual. `workflow.py` validates records and coordinates the three agents. `retrieval.py` indexes the chapter's available passages and ranks exact passage IDs and provisions ahead of BM25 text scores. `models.py` and `validation.py` define the data checks. `export.py` renders reports and publishes them in one run directory.

Both providers implement `decide(role, context, schema)`. The Evidence Agent chooses a search query. The Writer selects one retrieved passage and assembles its procedure. The Reviewer sees the proposed citation and excerpt for the current question. The controller publishes a step only when the passage is retrieved, has a curated procedure, is listed in `section_citations`, and passes review. A rejection returns the reason and search history to the Evidence Agent. If the agent repeats a query, the workflow can add useful words from the scenario question. Empty retrieval results skip the Writer and Reviewer. The configured budget is one retry per section.

## Streamlit dashboard

`app.py` builds the views with Streamlit and shares provider selection, pipeline execution, and export with the CLI through `run_and_export`. The run form starts generation only on submission. Session state keeps the latest result and report downloads available while the user switches views. `.streamlit/config.toml` controls the theme and local listener. Launch the app from the project checkout to load this configuration.

## Extend the project

Checkpointed CLI jobs persist section results with an integrity digest and use a SQLite lock to allow one writer per job. A section fingerprint includes the scenario, review configuration, provider model, prompts, and approved evidence. Resume also reruns the saved search queries locally to detect changes in candidate content or order. A new review increments the section revision, which is recorded in the exported summary.

The evidence filter withholds passages from sources marked `superseded` in the catalog, passages with recognised instruction-override wording, and actions with unresolved placeholders. The evidence report records each withheld passage ID and reason. The timeout test uses a simulated HTTP transport to exercise Groq's request retry limit without credentials or live network calls.

`sop_pipeline/run_store.py` uses Python’s built-in SQLite driver. The `runs` table holds the run ID, timestamp, case, provider and outcome. The `reports` table stores the four original files as bytes under the composite key `(run_id, name)`. Export inserts the bundle in one transaction and publishes the report directory before committing. Opening Saved runs imports verified folders missing from the database, including a folder published just before an interrupted commit. For a directory named `outputs`, the archive lives in its parent. Other custom output directories contain their own archive.

The college drill is available from the checkout through `demo.college_crisis.main`. Each input supplies an explicit `kind`. `demo/college_crisis/review_cases.json` maps scenario types to questions and approved passage IDs. The college drill and handoff CLI share the source library in `data/sources/`, the section reviewer, and the report exporter. Missing campus policies, unsupported legal claims, and requests outside the staff role are recorded as open items or explicit review decisions. Source-backed sections can run in Mock or Groq mode.

The campus view groups the 72 bank examples by type and includes the preset from each matching `test_cases` file. It opens on the privacy preset. Only Mock builds an in-memory preview. **Run review** invokes the selected provider and verifies the exported bundle before displaying **Draft saved**. The saved state is tied to the scenario and provider. The report browser is at `?view=saved` and the broader workspace is at `?view=workspace`. Dashboard tests exercise scenario selection, provider routing, saved runs, and report checksums.

1. Add source metadata to `data/sources/catalog.json` and the exact excerpt and locator to `data/sources/passages.jsonl`. Add a `procedure` with `role` and `action` when the passage supports an operational step. A passage without a procedure may provide context for the search.
2. Add the chapter and its required sections to `config/chapters.json`. Use `passage_ids` to define the search corpus and `section_citations` to name the passages approved for each section. Set `manual_case` to a demo that runs the entire chapter with its full corpus.
3. Add synthetic handoff questions to `data/scenarios.json` and add a case entry to `demo/handoff_cases.json`. Register the case in `DEMO_CASES` in `sop_pipeline/workflow.py`, add its display name to `CASE_LABELS` in `app.py`, and add exactly one expected outcome to `evaluation/cases.json`.
4. Add deterministic mock queries, expected citation IDs, and review reasons in `demo/mock_responses.json`.

Run `python -m pytest -q` and `python -m evaluation.run`. The Streamlit tests submit the run form, compare report downloads to files on disk, and check that rerendering the page does not generate another run. The fixture evaluation checks expected verdicts, citations, and retries. The retry-recovery case also checks retrieval order on each attempt.

For a package installation, run `python -m pip install -e ".[test]"` and verify the installed `sop-pipeline preflight` command. Provider credentials belong in the environment or the ignored `.env` file.
