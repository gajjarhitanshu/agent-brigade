# Contributing

Thanks for helping. This project is **local-first and free-only**: please do not add a feature that sends user documents to a third party, or one that
needs a paid service, as a default.

## Set up
```bash
./scripts/setup.sh && make dev          # see the README
make test && make lint                  # must pass before you open a pull request
```

## What a good change looks like
- **Tests.** Backend: `pytest` with the fake LLM in `backend/tests` (tests never call a real model). Web: `vitest`. A bug fix gets a test that fails without the fix.
- **Real behaviour.** If you touch prompts, retrieval, packs or the review rules, run `make eval` (about 25 minutes, real local models) and put the
  per-question results in the pull request. Many problems only show up on a real model. State honestly what got worse as well as what improved.
- **Safety checks stay on.** Do not weaken `verify_quotes`, citation or grounding checks to make a number look better.
- **Style.** `ruff` for Python (config in `backend/pyproject.toml`), `eslint` and `tsc` (via `pnpm typecheck`, which generates Next's route types first) for the web app. UI strings go in `web/src/i18n.ts`.
- **Dependencies.** Add one only if needed, and run `make licenses`; the project is AGPL-3.0, so a dependency must be compatible.
- **Privacy.** Never commit `.env`, documents, keys or personal data. `make audit` scans for them.

## Pull requests
Small and focused. Describe what changed and why, how you tested it, and anything you could not test (for example, you only have macOS).
By contributing you agree your work is licensed under the project's AGPL-3.0 licence. There is no contributor licence agreement.

## Bugs and ideas
Open an issue with the steps to reproduce, your OS, RAM and the git commit. For security problems see [SECURITY.md](SECURITY.md).
