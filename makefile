.PHONY: help install dev test lint format typecheck check clean docker-build docker-up docker-down docker-logs health ensure-venv

BLUE=\033[0;34m
GREEN=\033[0;32m
RED=\033[0;31m
NC=\033[0m

VENV_BIN=.venv/bin
PYTHON=$(VENV_BIN)/python
PIP=$(VENV_BIN)/pip
UVICORN=$(VENV_BIN)/uvicorn
PYTEST=$(VENV_BIN)/pytest
RUFF=$(VENV_BIN)/ruff
BLACK=$(VENV_BIN)/black
MYPY=$(VENV_BIN)/mypy

ensure-venv:
	@test -x "$(PYTHON)" || (echo "$(RED)✗ Виртуальное окружение .venv не найдено. Выполните: python3 -m venv .venv && make install$(NC)" && exit 1)

help: ## Показать это сообщение
	@echo "$(BLUE)Доступные команды:$(NC)"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(GREEN)%-20s$(NC) %s\n", $$1, $$2}'

install: ensure-venv ## Установить зависимости
	@echo "$(BLUE)Устанавливаю зависимости...$(NC)"
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt

dev: ensure-venv ## Запустить в режиме разработки (локально)
	@echo "$(BLUE)Запускаю сервер в режиме разработки...$(NC)"
	$(UVICORN) app.main:app --reload --host 0.0.0.0 --port 8000

test: ensure-venv ## Запустить тесты
	@echo "$(BLUE)Поднимаю тестовую БД...$(NC)"
	docker compose up test-db -d --wait
	@echo "$(BLUE)Поднимаю Redis...$(NC)"
	docker compose up redis -d --wait
	@echo "$(BLUE)Поднимаю ClickHouse...$(NC)"
	docker compose up clickhouse -d --wait
	@echo "$(BLUE)Запускаю тесты...$(NC)"
	$(PYTEST) $(filter-out $@,$(MAKECMDGOALS)) -v
	@echo "$(BLUE)Останавливаю всё...$(NC)"
	docker compose stop test-db
	docker compose stop redis
	docker compose stop clickhouse

lint: ensure-venv ## Проверить код линтером
	@echo "$(BLUE)Проверяю код с помощью ruff...$(NC)"
	$(RUFF) check app/ tests/

format: ensure-venv ## Отформатировать код
	@echo "$(BLUE)Форматирую код с помощью black...$(NC)"
	$(BLACK) app/ tests/

typecheck: ensure-venv ## Проверить типы с помощью mypy
	@echo "$(BLUE)Проверяю типы...$(NC)"
	$(MYPY) app/

check: lint typecheck ## Запустить проверки
	@echo "$(GREEN)✓ Все проверки пройдены!$(NC)"

clean: ## Очистить временные файлы
	@echo "$(BLUE)Очищаю временные файлы...$(NC)"
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
	rm -rf htmlcov/ .coverage coverage.xml
	@echo "$(GREEN)✓ Очистка завершена!$(NC)"

docker-build: ## Собрать Docker образ
	@echo "$(BLUE)Собираю Docker образ...$(NC)"
	docker compose build

docker-up: ## Запустить API
	@echo "$(BLUE)Запускаю API...$(NC)"
	docker compose down
	docker compose up -d --force-recreate --build
	@echo "$(GREEN)✓ API запущен$(NC)"

docker-down: ## Остановить API
	@echo "$(BLUE)Останавливаю API...$(NC)"
	docker compose down

docker-logs: ## Показать логи API
	docker compose logs -f api

health: ## Проверить /health и /ready
	@echo "$(BLUE)Проверяю здоровье сервиса...$(NC)"
	@echo "API Health:"
	@curl -s http://localhost/health | python -m json.tool || echo "$(RED)✗ API недоступен$(NC)"
	@echo "\nAPI Ready:"
	@curl -s http://localhost/ready | python -m json.tool || echo "$(RED)✗ API не готов$(NC)"

.DEFAULT_GOAL := help
