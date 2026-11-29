.PHONY: run test lint security deadcode eval audit frontend-build frontend-test clean

PYTHON := $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; elif [ -x .venv/Scripts/python.exe ]; then echo .venv/Scripts/python.exe; else echo python; fi)

run:
	$(PYTHON) -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload

test:
	$(PYTHON) -m pytest --cov=backend/app --cov-fail-under=95 --cov-report=term-missing

lint:
	$(PYTHON) -m ruff check backend tests evals
	$(PYTHON) -m black --check backend tests evals
	$(PYTHON) -m mypy backend/app

security:
	$(PYTHON) -m bandit -r backend/app -ll

deadcode:
	$(PYTHON) -m vulture backend tests evals --min-confidence 80

eval:
	$(PYTHON) evals/run_eval.py --mock

eval-live:
	$(PYTHON) evals/run_eval.py --live

audit:
	$(PYTHON) -m pip_audit -r requirements.txt

frontend-build:
	cd frontend && npm ci && npm run build

frontend-test:
	cd frontend && npm run format:check && npm run typecheck && npm run lint && npm run test:coverage

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage coverage.json htmlcov frontend/dist frontend/coverage
