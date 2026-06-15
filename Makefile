.PHONY: help up down up-notebook up-maestro up-all logs logs-notebook logs-maestro ps clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------------------
# Service management
# ---------------------------------------------------------------------------

up-all: ## Start all services (Open Notebook + Maestro)
	docker compose --profile notebook --profile maestro up -d

up-notebook: ## Start Open Notebook services only
	docker compose --profile notebook up -d

up-maestro: ## Start Maestro services only
	docker compose --profile maestro up -d

up: up-all ## Alias for up-all

down: ## Stop all services
	docker compose --profile notebook --profile maestro down

restart: down up ## Restart all services

# ---------------------------------------------------------------------------
# Logs
# ---------------------------------------------------------------------------

logs: ## Tail logs for all services
	docker compose --profile notebook --profile maestro logs -f

logs-notebook: ## Tail logs for Open Notebook
	docker compose --profile notebook logs -f

logs-maestro: ## Tail logs for Maestro
	docker compose --profile maestro logs -f

# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

ps: ## Show running services
	docker compose --profile notebook --profile maestro ps

# ---------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------

clean: ## Stop services and remove volumes (DATA LOSS!)
	docker compose --profile notebook --profile maestro down -v
	rm -rf data/

# ---------------------------------------------------------------------------
# Development
# ---------------------------------------------------------------------------

dev-notebook: ## Run Open Notebook in development mode
	cd open-notebook && make dev

dev-maestro-backend: ## Run Maestro backend in development mode
	cd maestro/maestro_backend && uvicorn main:app --reload --host 0.0.0.0 --port 8000

dev-maestro-frontend: ## Run Maestro frontend in development mode
	cd maestro/maestro_frontend && npm run dev

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

setup: ## Initial setup - copy env file
	@if [ ! -f .env ]; then cp .env.example .env && echo "Created .env from .env.example - please edit it with your settings"; else echo ".env already exists"; fi
