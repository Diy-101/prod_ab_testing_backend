.PHONY: help install dev test lint format clean docker-build docker-up docker-down docker-logs

# Цвета для вывода
BLUE=\033[0;34m
GREEN=\033[0;32m
RED=\033[0;31m
NC=\033[0m

help: ## Показать это сообщение
	@echo "$(BLUE)Доступные команды:$(NC)"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(GREEN)%-20s$(NC) %s\n", $$1, $$2}'

install: ## Установить зависимости
	@echo "$(BLUE)Устанавливаю зависимости...$(NC)"
	pip install --upgrade pip
	pip install -r requirements.txt

dev: ## Запустить в режиме разработки (локально)
	@echo "$(BLUE)Запускаю сервер в режиме разработки...$(NC)"
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

test: ## Запустить тесты
	@echo "$(BLUE)Запускаю тесты...$(NC)"
	pytest tests/ -v

test-cov: ## Запустить тесты с покрытием
	@echo "$(BLUE)Запускаю тесты с покрытием...$(NC)"
	pytest tests/ -v --cov=app --cov-report=html --cov-report=term

test-unit: ## Запустить только unit тесты
	@echo "$(BLUE)Запускаю unit тесты...$(NC)"
	pytest tests/unit/ -v -m unit

test-integration: ## Запустить только integration тесты
	@echo "$(BLUE)Запускаю integration тесты...$(NC)"
	pytest tests/integration/ -v -m integration

lint: ## Проверить код линтером
	@echo "$(BLUE)Проверяю код с помощью ruff...$(NC)"
	ruff check app/ tests/

lint-fix: ## Исправить проблемы линтера автоматически
	@echo "$(BLUE)Исправляю проблемы автоматически...$(NC)"
	ruff check app/ tests/ --fix

format: ## Отформатировать код
	@echo "$(BLUE)Форматирую код с помощью black...$(NC)"
	black app/ tests/

format-check: ## Проверить форматирование без изменений
	@echo "$(BLUE)Проверяю форматирование...$(NC)"
	black app/ tests/ --check

typecheck: ## Проверить типы с помощью mypy
	@echo "$(BLUE)Проверяю типы...$(NC)"
	mypy app/

check: lint format-check typecheck ## Запустить все проверки
	@echo "$(GREEN)✓ Все проверки пройдены!$(NC)"

clean: ## Очистить временные файлы
	@echo "$(BLUE)Очищаю временные файлы...$(NC)"
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	find . -type f -name "*.pyo" -delete
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
	rm -rf htmlcov/ .coverage coverage.xml
	@echo "$(GREEN)✓ Очистка завершена!$(NC)"

# Docker команды

docker-build: ## Собрать Docker образ
	@echo "$(BLUE)Собираю Docker образ...$(NC)"
	docker compose build

docker-up: ## Запустить все сервисы
	@echo "$(BLUE)Запускаю все сервисы...$(NC)"
	docker compose up -d
	@echo "$(GREEN)✓ Сервисы запущены! Проверяю готовность...$(NC)"
	@sleep 5
	@curl -s http://localhost/health || echo "$(RED)Ошибка: API не отвечает$(NC)"

docker-down: ## Остановить все сервисы
	@echo "$(BLUE)Останавливаю сервисы...$(NC)"
	docker compose down

docker-down-v: ## Остановить сервисы и удалить volumes
	@echo "$(RED)Останавливаю сервисы и удаляю данные...$(NC)"
	docker compose down -v

docker-logs: ## Показать логи всех сервисов
	docker compose logs -f

docker-logs-api: ## Показать логи API
	docker compose logs -f api

docker-logs-worker: ## Показать логи Celery worker
	docker compose logs -f celery_worker

docker-logs-beat: ## Показать логи Celery beat
	docker compose logs -f celery_beat

docker-ps: ## Показать статус контейнеров
	docker compose ps

docker-restart: ## Перезапустить все сервисы
	@echo "$(BLUE)Перезапускаю сервисы...$(NC)"
	docker compose restart

docker-rebuild: docker-down docker-build docker-up ## Пересобрать и запустить заново

docker-shell-api: ## Войти в shell API контейнера
	docker compose exec api bash

docker-shell-db: ## Войти в PostgreSQL shell
	docker compose exec db psql -U lotty_user -d lotty_db

docker-shell-redis: ## Войти в Redis shell
	docker compose exec redis redis-cli

# Database команды

db-migrate: ## Применить миграции
	@echo "$(BLUE)Применяю миграции...$(NC)"
	docker compose exec db psql -U lotty_user -d lotty_db -f /docker-entrypoint-initdb.d/init.sql

db-reset: ## Сбросить базу данных (ОСТОРОЖНО!)
	@echo "$(RED)ВНИМАНИЕ: Все данные будут удалены!$(NC)"
	@read -p "Продолжить? [y/N] " -n 1 -r; \
	echo; \
	if [[ $$REPLY =~ ^[Yy]$$ ]]; then \
		docker compose down -v; \
		docker compose up -d db; \
		sleep 10; \
		docker compose up -d; \
	fi

# Утилиты

seed: ## Заполнить БД тестовыми данными
	@echo "$(BLUE)Заполняю БД тестовыми данными...$(NC)"
	docker compose exec api python scripts/seed_data.py

health: ## Проверить здоровье сервисов
	@echo "$(BLUE)Проверяю здоровье сервисов...$(NC)"
	@echo "API Health:"
	@curl -s http://localhost/health | python -m json.tool || echo "$(RED)✗ API недоступен$(NC)"
	@echo "\nAPI Ready:"
	@curl -s http://localhost/ready | python -m json.tool || echo "$(RED)✗ API не готов$(NC)"

watch-logs: ## Следить за логами в реальном времени
	docker compose logs -f --tail=100

.DEFAULT_GOAL := help
