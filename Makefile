.PHONY: help up down logs ps migrate superuser seed seed-reset lint format check test shell

.DEFAULT_GOAL := help

help:
	@echo "Available commands:"
	@echo "  make up          Build and start Docker Compose stack"
	@echo "  make down        Stop Docker Compose stack"
	@echo "  make logs        Tail Django container logs"
	@echo "  make ps          Show container status"
	@echo "  make migrate     Apply Django database migrations"
	@echo "  make superuser   Create Django Admin superuser"
	@echo "  make seed        Seed demo data (idempotent)"
	@echo "  make seed-reset  Reset and recreate demo data"
	@echo "  make lint        Run Ruff lint and format checks"
	@echo "  make format      Auto-fix imports and format code with Ruff"
	@echo "  make check       Run DB, migrations, and OpenAPI schema checks"
	@echo "  make test        Run full Django test suite"
	@echo "  make shell       Open Django shell"

up:
	docker compose up --build -d

down:
	docker compose down

logs:
	docker compose logs -f django

ps:
	docker compose ps

migrate:
	docker compose exec django python manage.py migrate

superuser:
	docker compose exec django python manage.py createsuperuser

seed:
	docker compose exec django python manage.py seed_demo

seed-reset:
	docker compose exec django python manage.py seed_demo --reset

lint:
	ruff check .
	ruff format --check .

format:
	ruff check --fix .
	ruff format .

check:
	docker compose exec django python manage.py check --database default
	docker compose exec django python manage.py makemigrations --check --dry-run
	docker compose exec django python manage.py spectacular --validate --fail-on-warn

test:
	docker compose exec django python manage.py test

shell:
	docker compose exec django python manage.py shell
