# Design decisions

## Scope and chapter choices

The working audience is staff preparing handoffs at mental health establishments in India. Discharge planning covers when the process applies and what the plan should describe. Confidentiality covers recipients and purpose for one care-related disclosure exception. These chapters share a handoff scenario type and can use statutory passages with exact locators.

## Three agents and local search

Query selection, step drafting, and evidence review use separate prompts and schemas. The agents pass decisions through a local Python controller. The Evidence Agent can rephrase the query after rejection, while a one-retry budget bounds cost and runtime. Exact provision and passage ID matches rank first. BM25 weighs the words in the excerpt and locator, and passage IDs break score ties. Stable ordering and deterministic fixtures make it possible to replay all cases in mock mode. [BM25 reference](https://nlp.stanford.edu/IR-book/html/htmledition/okapi-bm25-a-non-binary-model-1.html)

## Cited procedures instead of excerpts alone

Each publishable passage pairs the exact source excerpt with a curated role and action. The Writer assembles that step after retrieval. The Reviewer assesses the proposed citation against the question and rubric. The controller also checks the citation against the approval list for that section. This lets search find related material while the workflow rejects a citation that applies to a different question. The evidence report preserves the query, ranked candidates, and reason for every decision.

For the `retry_recovery` case, the first query intentionally retrieves a related passage that answers a different question. A refined query finds the supporting provision. The `missing_plan_contents` case shows that a chapter can preserve one supported step while recording a separate unresolved question.

## Commands and deliverables

The full manual command runs the configured chapters in order. The case command demonstrates individual success, recovery, or unresolved behavior. The operator can inspect readable Markdown and the structured review summary from the same run. The full manual, operator instructions, and developer instructions serve different audiences.
