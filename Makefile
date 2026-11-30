PYTHON := $(if $(wildcard .venv/bin/python3),.venv/bin/python3,python3)
WRANGLER_ENV := XDG_CONFIG_HOME=$(CURDIR)/.wrangler
DB_NAME := archive-search

.PHONY: build init-db init-db-remote index rebuild-index serve serve-static dev deploy deploy-site

build:
	$(PYTHON) build.py

init-db:
	$(WRANGLER_ENV) wrangler d1 execute $(DB_NAME) --local --file=search/schema.sql

init-db-remote:
	$(WRANGLER_ENV) wrangler d1 execute $(DB_NAME) --remote --file=search/schema.sql

index: build init-db
	$(WRANGLER_ENV) wrangler d1 execute $(DB_NAME) --local --file=search/seed.sql
	rm -rf .wrangler/state/v3/cache

rebuild-index: index

serve:
	$(WRANGLER_ENV) wrangler dev --local

serve-static:
	miniserve dist --index index.html

dev: index serve

deploy: build
	$(PYTHON) scripts/sync_d1.py --remote --db $(DB_NAME)
	$(WRANGLER_ENV) wrangler deploy

deploy-site: build
	$(WRANGLER_ENV) wrangler deploy
