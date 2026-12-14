# SPDX-License-Identifier: Apache-2.0
.PHONY: dev demo doctor down seed migrate test test-parallel test-fast runtime-imports css-check lint fmt type contracts spdx licences css css-watch ci

UV ?= uv

dev:  ## app + metadata Postgres + sample MySQL/Postgres + Mailpit
	@test -f .env || cp .env.example .env
	@mkdir -p data/sample  # ours, not root's: Docker creates a missing bind-mount folder as root on Linux/WSL, and `make seed` writes here
	docker compose up -d --build --wait
	@# the ports Compose actually published (an override may sit in .env only)
	@app_address=$$(docker compose port app 8000); \
		mail_address=$$(docker compose port mailpit 8025); \
		echo "app http://localhost:$${app_address##*:}/healthz · mail http://localhost:$${mail_address##*:}"

CURRENCY ?= USD

demo:  ## the whole thing in one go: dev stack, sample data, Indigo Thread set up (its own nightly runs paused), the 1 Nov night run, a one-time sign-in link and that brief's link (CURRENCY=INR for rupees)
	$(MAKE) dev
	@# the host-side seed needs the ports Compose actually published (an override may sit in .env only)
	@set -e; \
		erp_address=$$(docker compose port erp-db 3306); \
		sales_address=$$(docker compose port sales-dw 5432); \
		OTHOR_ERP_DB_PORT="$${erp_address##*:}" OTHOR_SALES_DW_PORT="$${sales_address##*:}" $(MAKE) seed
	docker compose exec -T app othor demo --currency $(CURRENCY)

doctor:  ## before `make demo`: Docker + Compose v2, uv, make, WSL 2 and the six host ports, each with its fix
	@python3 scripts/doctor.py

down:
	docker compose down

SCALE ?= default

seed:  ## generate Indigo Thread into erp_db, sales_dw and the Sheets fixtures (SCALE=large for perf)
	$(UV) run othor seed --scale $(SCALE)

migrate:
	$(UV) run othor migrate

test:  ## unit + guards + sample company + integration (needs `make dev`)
	$(UV) run pytest

test-parallel:  ## the whole suite as CI runs it: in parallel on every core, then integration alone (needs `make dev`)
	$(UV) run pytest -n auto --dist loadfile tests/unit tests/detectors tests/guards tests/ui tests/sample_company tests/web tests/e2e tests/integration/test_run_sample.py tests/integration/test_series_versions.py
	$(UV) run pytest tests/integration --ignore=tests/integration/test_run_sample.py --ignore=tests/integration/test_series_versions.py

test-fast:  ## no containers needed
	OTHOR_TEST_SKIP_DB=1 $(UV) run pytest

lint:
	$(UV) run ruff check .
	$(UV) run ruff format --check .

fmt:
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

type:
	$(UV) run mypy

test-large: ## the 4,000-table scan (after make seed SCALE=large)
	OTHOR_TEST_LARGE=1 $(UV) run pytest -s tests/integration/test_large_scan.py

contracts:
	$(UV) run lint-imports

css:  ## Tailwind v4 standalone (pinned, checksum-verified): static/css/app.<sha8>.css + manifest
	$(UV) run python scripts/build_css.py

PROD_ENV ?= /tmp/othor-prod-env
runtime-imports:  ## every shipped module imports with production dependencies only (0.39)
	UV_PROJECT_ENVIRONMENT=$(PROD_ENV) $(UV) sync --frozen --no-dev
	UV_PROJECT_ENVIRONMENT=$(PROD_ENV) $(UV) run --no-sync python scripts/check_runtime_imports.py

css-check:  ## fail if the built CSS is missing or stale (CI and the image build, M12b)
	$(UV) run python scripts/build_css.py --check

css-watch:  ## rebuild on change (make dev also runs this in the css service)
	$(UV) run python scripts/build_css.py --watch

spdx:  ## every source file names its licence (M20.5; --fix adds the missing lines)
	$(UV) run python scripts/check_spdx.py

licences:  ## every shipped package and asset has an allowed licence; writes THIRD_PARTY_LICENSES
	$(UV) run python scripts/check_licences.py --write THIRD_PARTY_LICENSES

ci: lint type contracts spdx licences css css-check test
