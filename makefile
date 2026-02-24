.PHONY: help install dev test lint format typecheck check clean docker-build docker-up docker-down docker-logs health ensure-venv demo-newman-check demo-wait-ready demo-reset demo-seed demo-run demo-verify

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
DEMO_COLLECTION=docs/demo/postman/ab-platform-demo.postman_collection.json
DEMO_REPORTS_DIR=docs/demo/reports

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

demo-newman-check: ## Проверить наличие newman
	@command -v newman >/dev/null 2>&1 || (echo "$(RED)✗ newman не найден. Установите: npm i -g newman$(NC)" && exit 1)

demo-wait-ready: ## Дождаться готовности API (/ready)
	@echo "$(BLUE)Ожидаю готовность API (/ready)...$(NC)"
	@for i in $$(seq 1 60); do \
		if curl -fsS http://localhost/ready >/dev/null; then \
			echo "$(GREEN)✓ API готов$(NC)"; \
			exit 0; \
		fi; \
		sleep 2; \
	done; \
	echo "$(RED)✗ API не готов после ожидания$(NC)"; \
	exit 1

demo-reset: ## Сбросить демо-окружение в чистое состояние
	@$(MAKE) demo-wait-ready
	@$(MAKE) health

demo-seed: demo-newman-check ## Инициализировать демо-контекст
	@echo "$(BLUE)Инициализирую demo seed через Postman folder '00 - Bootstrap & Setup'...$(NC)"
	@mkdir -p $(DEMO_REPORTS_DIR)
	newman run $(DEMO_COLLECTION) \
		--folder "00 - Bootstrap & Setup" \
		--reporters cli,json,junit \
		--reporter-json-export $(DEMO_REPORTS_DIR)/seed-report.json \
		--reporter-junit-export $(DEMO_REPORTS_DIR)/seed-report.xml

demo-run: demo-newman-check ## Запустить полный Postman demo flow и сохранить отчет
	@echo "$(BLUE)Запускаю полный demo flow через Postman/newman...$(NC)"
	@mkdir -p $(DEMO_REPORTS_DIR)
	newman run $(DEMO_COLLECTION) \
		--reporters cli,json,junit \
		--reporter-json-export $(DEMO_REPORTS_DIR)/demo-report.json \
		--reporter-junit-export $(DEMO_REPORTS_DIR)/demo-report.xml

demo-verify: ## Полная верификация: docker-up -> demo-reset -> demo-seed -> newman -> отчет
	@$(MAKE) docker-up
	@$(MAKE) demo-reset
	@$(MAKE) demo-seed
	@$(MAKE) demo-run
	@echo "$(GREEN)✓ demo-verify завершен. Отчеты: $(DEMO_REPORTS_DIR)$(NC)"

.DEFAULT_GOAL := help
