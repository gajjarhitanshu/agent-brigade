# Community packs

A **pack** is a whole use case in one YAML file: the roles the manager may hire, the tools each role may use, token budgets, a review checklist,
and optional code-level safeguards. Anything in `packs/` or `packs/community/` appears in the order form after a restart.

## Add one
1. Copy [`_template.yaml`](_template.yaml) to `packs/community/<your_pack_id>.yaml` (files starting with `_` are ignored by the loader).
2. Edit the `id` (unique, `lowercase_with_underscores`), roles and prompts. Tools you may use: `kb_search`, `pdf_parse`, `calculator`, `date_calc`.
   Role budgets are tokens per task attempt; the manager can never change them.
3. Add a sample input (a short document and a question) next to it, for example `<your_pack_id>.sample.md`.
4. Check it loads: `cd backend && uv run python -c "from app.packs.loader import load_all; from app.llm.config import load_models_config as m; print(list(load_all(m())))"`
5. Run it on the real local models with your sample, and say honestly in the pull request what worked and what did not.

## Safeguards worth turning on
`require_citations` (answers must cite retrieved chunks), `verify_quotes` (quotations must be word for word in the cited chunk),
`cite_every_claim`, `ground_tool_inputs` (calculation inputs must come from the documents), `no_assumptions`, `allow_not_found`,
and a `disclaimer`. See `packs/contract_qa.yaml` for all of them in use.

Ideas people have asked for: resume shortlist, vendor quote comparison, rental agreement checker, research brief with fact-checker.
