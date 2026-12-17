.PHONY: help setup dev stop check password test lint eval samples licenses audit
help:           ## list commands
	@grep -E '^[a-z]+:.*##' Makefile | sed 's/:.*##/\t/'
setup:          ## first-time setup (checks, .env, Docker, models, dependencies, password)
	./scripts/setup.sh
dev:            ## start API, worker and web in the background
	./scripts/dev.sh
stop:           ## stop what `make dev` started
	./scripts/stop.sh
check:          ## verify the machine is ready (read-only)
	./scripts/check_setup.sh
password:       ## set the owner password
	cd backend && uv run python -m app.auth set-password
test:           ## all tests (no real model is called)
	cd backend && uv run pytest -q
	cd web && pnpm test
lint:           ## lint and typecheck
	cd backend && uv run ruff check .
	cd web && pnpm lint && pnpm exec tsc --noEmit
eval:           ## contract evaluation on the real local models (~25 min)
	cd backend && uv run python -m app.evals --pack contract_qa
samples:        ## generate the synthetic sample PDFs to try the app with
	cd backend && uv run python -m app.evals.samples && uv run python -m app.evals.contract_corpus
licenses:       ## check dependency licences
	cd backend && uv run python ../scripts/check_licenses.py
audit:          ## scan files and history for secrets and personal data
	cd backend && uv run python ../scripts/audit_repo.py
