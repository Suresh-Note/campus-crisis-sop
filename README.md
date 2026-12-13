# Mental Wellness Crisis Response SOP Pipeline

Generate a five-chapter mental wellness crisis response SOP for Demo Engineering College. The full-manual run reviews the evidence for each action, scores the draft out of 100 and lists the issues that block publication. The original two-chapter healthcare example is available with `--handoff-manual`.

## Quick start on Windows

From the project folder, run these commands in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m sop_pipeline --all-chapters
```

The default provider is **mock**. After package installation, it runs offline without credentials. Open the printed output folder for the draft, references, evidence report, and review summary.

For the same five chapters with a fictional college policy supplied, run
`python -m sop_pipeline --all-chapters --training-policy`. The five clauses in
`config/synthetic_college_policy.json` cover handoff, welfare checks, records,
follow-up and exercise approval. The audit checks those passages alongside the
public sources. The training run saves a draft unless you explicitly request
local publication. Omit the flag to demonstrate how missing policy blocks release.

## Streamlit dashboard

From the project folder with the virtual environment active, run:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open [http://127.0.0.1:8501](http://127.0.0.1:8501). The review opens on a fictional privacy request about the hostel log. Select a scenario type, then choose an example or paste a fictional question directly into **Synthetic scenario** and press **Enter**. Choose **Mock** for an offline review or **Groq (LLM)** with `GROQ_API_KEY` configured. **Run review** saves the report bundle to `outputs/`. Use **SOP Draft**, **Evidence**, and **Open Items** to inspect the result.

Choose **Saved runs** to reopen a verified report or download it. The **Open SOP workspace** link on that page leads to the chapter and full-manual tools. Press Ctrl+C in PowerShell to stop the server. The dashboard requires Python 3.11 or later.

SQLite stores run metadata and all four reports in `runs.sqlite3` beside `app.py`. Each run also has a folder in `outputs/` containing its Markdown and JSON exports. Saved runs imports existing verified folders automatically. SQLite comes with Python.

## Project structure

```text
mental-wellness-sop/
|-- app.py                 Streamlit dashboard
|-- .streamlit/            Dashboard theme and local server settings
|-- sop_pipeline/          CLI, agents, local search, providers, and export
|-- config/               Chapters and review rubric
|-- data/                 Synthetic handoff input and the shared source library
|-- demo/
|   |-- handoff_cases.json     Seven handoff and confidentiality cases
|   |-- mock_responses.json   Mock agent decisions for the handoff cases
|   |-- college_crisis/       College runner, case rules, and synthetic examples
|-- evaluation/           Expected results and evaluation command
|-- tests/                Automated checks
|-- docs/                 Operator manual, developer manual, and design choices
|-- ai_interaction_log/   AI disclosure and conversation transcripts
|-- outputs/              Generated report bundles
|-- requirements.txt      Python dependencies
|-- pyproject.toml        Packaging and CLI configuration
|-- .gitignore            Keeps credentials and generated files out of Git
```

## How agentic RAG works

1. The **Evidence Agent** chooses a search query. Python ranks exact passage IDs and statutory provisions first, then scores the remaining passages using BM25.
2. The **Writer Agent** selects a retrieved passage and uses its curated role and action to create a cited step.
3. The **Reviewer Agent** evaluates the proposed citation in isolation. Python also checks that the retrieved citation is approved for that section before accepting it.
4. If review or citation validation fails, the Evidence Agent receives the reason and can refine the query. Empty searches skip drafting and model review. Questions still missing evidence after the retry appear as unresolved.

Mock mode uses prepared decisions and runs the same search, citation checks, and report generation. Groq generates the agent decisions live from synthetic scenario data and supplied excerpts.

## Verify the project end to end

In the Campus Crisis SOP screen, keep **Privacy request** and **Mock** selected and click **Run review**. The privacy guidance has a citation. The college disclosure policy remains open for human review. To try the handoff examples, choose **Saved runs → Open SOP workspace**.

```powershell
.\.venv\Scripts\python.exe -m sop_pipeline --case retry_recovery
.\.venv\Scripts\python.exe -m sop_pipeline --case missing_plan_contents
.\.venv\Scripts\python.exe -m sop_pipeline preflight
.\.venv\Scripts\python.exe -m evaluation.run
.\.venv\Scripts\python.exe -m pytest -q
```

Create or edit `.env` in the project root and set `GROQ_API_KEY` locally. Choose **Groq → Full manual** in Streamlit, or use `--provider groq --all-chapters` in the CLI. Keep `.env` out of Git and submission artifacts.

### Compare Mock and Groq

The [three-case comparison](evaluation/provider_comparison.md) records accepted citations, open items, workflow retries, elapsed seconds, and a link to each run’s evidence report. In the recorded retry case, both providers initially selected `MHCA-98-2`. The controller rejected that citation for the applicability question. Groq’s next search still mentioned section 98(2), but the search also returned `MHCA-98-3`, which Groq selected and the reviewer accepted.

To repeat the six runs with the configured Groq key and write a new comparison:

```powershell
.\.venv\Scripts\python.exe -m evaluation.compare_providers --report evaluation/comparison_new.md
```

- [Operator manual](docs/operator_manual.md)
- [Developer manual](docs/developer_manual.md)
- [Design decisions](docs/design_decisions.md)
- [AI disclosure and transcripts](ai_interaction_log/shareable_links.md)
