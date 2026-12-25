# Торговый журнал: основные команды. Требуются Python 3.12+ и Node.js 20+.
PY ?= python3.12
VENV = .venv
VPY = $(VENV)/bin/python

.PHONY: install build run seed dev test format backup update

install:            ## Установить зависимости бэкенда и фронтенда и собрать фронтенд
	test -d $(VENV) || $(PY) -m venv $(VENV)
	$(VPY) -m pip install -q --upgrade pip
	$(VPY) -m pip install -q -r backend/requirements.txt
	cd frontend && npm ci
	$(MAKE) build

build:              ## Собрать фронтенд (frontend/dist раздаёт FastAPI)
	cd frontend && npm run build

run:                ## Запуск: http://127.0.0.1:8000
	$(VPY) run.py

seed:               ## Импортировать демо-данные из samples/*.xlsx в новый счёт
	$(VPY) run.py --seed-only

dev:                ## Разработка: API с автоперезагрузкой + Vite на http://127.0.0.1:5173
	$(VPY) run.py --reload --no-browser & cd frontend && npm run dev

test:               ## Тесты расчётов и API
	cd backend && ../$(VPY) -m pytest -q

format:             ## Отформатировать код (ruff, prettier)
	$(VPY) -m ruff check --fix backend run.py
	$(VPY) -m ruff format backend run.py
	cd frontend && npx prettier --write src

backup:             ## Бэкап папки data/ в data/backups/backup_<дата>.zip
	$(VPY) -c "import sys; sys.path.insert(0, 'backend'); from app.services.backup import create_backup; print(create_backup())"

update:             ## Обновление после git pull: зависимости, миграции применятся при запуске
	$(VPY) -m pip install -q -r backend/requirements.txt
	cd frontend && npm ci && npm run build
