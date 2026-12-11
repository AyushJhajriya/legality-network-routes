COMPOSE ?= docker-compose
DC = $(COMPOSE) -p leegality_routes
AS_ME = -u $(shell id -u):$(shell id -g)

.DEFAULT_GOAL := help
.PHONY: help up down ps logs superuser test migrations shell clean coverage perf-up perf-seed perf-run perf-down

help: ## List available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-11s %s\n", $$1, $$2}'

up: ## Build images and start db, redis, migrations and the API on http://127.0.0.1:8800
	$(DC) build migrate web
	@# compose v1 crashes recreating containers on newer engines (KeyError 'ContainerConfig'): remove, then create.
	$(DC) rm -fs migrate web
	$(DC) up -d web

down: ## Stop and remove containers (data volume is kept)
	$(DC) down

ps: ## Show container status
	$(DC) ps

logs: ## Follow API logs
	$(DC) logs -f web

superuser: ## Create an admin login (interactive; stack must be up)
	$(DC) exec web python manage.py createsuperuser

test: ## Run the test suite in Docker (ARGS="-k name" to filter)
	$(DC) build test
	$(DC) run --rm $(AS_ME) test pytest $(ARGS)

migrations: ## Generate migrations after model changes
	$(DC) run --rm $(AS_ME) test python manage.py makemigrations routing

shell: ## Django shell
	$(DC) run --rm $(AS_ME) test python manage.py shell

clean: ## Stop everything and delete the database volume
	$(DC) down -v --remove-orphans
coverage: ## Run tests with a branch-coverage report
	$(DC) build test
	$(DC) run --rm $(AS_ME) test pytest --cov --cov-report=term-missing $(ARGS)

# Load testing: a separate stack (own volume, port 8801) so dev data is never touched.
PERF_WORKERS ?= 12
PERF = API_PORT=8801 WEB_CONCURRENCY=$(PERF_WORKERS) $(COMPOSE) -p leegality_routes_perf
PERF_HOST = http://127.0.0.1:8801
USERS ?= 50
DURATION ?= 60s
PAIRS ?= uniform
USER_RPS ?=
WRITE_WEIGHT ?= 2

perf-up: ## Start the load-test stack on http://127.0.0.1:8801
	$(PERF) build migrate web
	$(PERF) rm -fs migrate web
	$(PERF) up -d web

perf-seed: ## Seed the load-test stack (ARGS="--nodes 10000 --out-degree 5")
	$(PERF) exec -T web python manage.py seed_graph --clear $(ARGS)

perf-run: ## Run locust headless (USERS DURATION PAIRS=uniform|hot USER_RPS WRITE_WEIGHT); needs requirements-perf.txt
	PAIRS=$(PAIRS) USER_RPS=$(USER_RPS) WRITE_WEIGHT=$(WRITE_WEIGHT) .venv/bin/locust -f perf/locustfile.py --host $(PERF_HOST) --headless -u $(USERS) -r $(USERS) -t $(DURATION) --only-summary

perf-down: ## Stop the load-test stack and delete its data
	$(PERF) down -v --remove-orphans
