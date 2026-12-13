# Self-3-Trader: development commands (implementation plan, section 1).
#
#   make setup     install the locked dependencies of backend/ and frontend/
#   make gen       regenerate Protocol Buffers code, the OpenAPI schema and types, the wire fixture
#   make check     lint (ruff, Prettier), type checks, tests, the generated-code check and the
#                  licence check
#   make properties
#                  the property tests with new examples; `make check` draws the same ones on
#                  every run (backend/tests/conftest.py). Before a package is closed, on an
#                  idle machine
#   make e2e       build the frontend and run the browser suite in Chromium, Firefox and WebKit
#   make prf08     the kept measurement of PRF-08: the frames of the chain grid while its cells
#                  stream, in the three engines one after the other (a quarter of an hour, on an
#                  idle machine; it prints the load average with its figures)
#   make prf02     the kept measurement of PRF-02: from a changed control of the payoff panel to
#                  its redrawn frame, in the three engines one after the other (about a quarter of
#                  an hour, on an idle machine; it prints the load average with its figures)
#   make notlive   the kept measurement of how long a market-implied number of a ticket is not
#                  live after the stream comes back: ten drops of the fake stream, in Chromium
#                  (some minutes; it prints the load average with its figures)
#   make licences  the licence check alone
#   make audit     known vulnerabilities in both lock files (needs the network)
#
# The recipes stay one line each (macOS ships GNU make 3.81); logic lives in the scripts.

BACKEND := cd backend &&
FRONTEND := cd frontend &&

# The licence policy (QA-07: allow-list and named exceptions) lives in backend/tools/licences.py.

.PHONY: setup gen check lint types test properties gen-check licences audit e2e prf08 prf02 notlive

setup:
	$(BACKEND) uv sync --locked
	$(FRONTEND) npm ci --ignore-scripts --no-audit --no-fund

gen:
	$(BACKEND) uv run python tools/generate.py

check: lint types test gen-check licences

lint:
	$(BACKEND) uv run ruff check .
	$(BACKEND) uv run ruff format --check .
	$(FRONTEND) npx prettier --check .

types:
	$(BACKEND) uv run pyright
	$(FRONTEND) npm run --silent check

test:
	$(BACKEND) uv run pytest
	$(FRONTEND) npx vitest run

properties:
	$(BACKEND) HYPOTHESIS_PROFILE=explore uv run pytest -m hypothesis

gen-check:
	$(BACKEND) uv run python tools/generate.py --check

licences:
	$(BACKEND) uv run python tools/licences.py

audit:
	$(BACKEND) uv run python tools/audit.py

e2e:
	$(FRONTEND) npm run --silent build
	$(FRONTEND) npx playwright test

prf08:
	$(FRONTEND) npm run --silent build
	$(FRONTEND) npx playwright test -c playwright.measure.config.ts

prf02:
	$(FRONTEND) npm run --silent build
	$(FRONTEND) npx playwright test -c playwright.prf02.config.ts

notlive:
	$(FRONTEND) npm run --silent build
	$(FRONTEND) npx playwright test -c playwright.notlive.config.ts
