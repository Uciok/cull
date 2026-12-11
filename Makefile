.PHONY: install test test-db lint fmt models up down logs ps eval ui-install ui-dev ui-test

FACE_MODEL_URL := https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
YUNET_URL := https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx

install:
	uv sync

test:
	uv run pytest

TEST_DB_URL := postgresql+psycopg://postgres:cull@127.0.0.1:55432/cull_test

# Throwaway Postgres for the DB tests (port 55432, localhost only).
test-db:
	@docker start cull-test-pg >/dev/null 2>&1 || docker run -d --name cull-test-pg \
		-e POSTGRES_PASSWORD=cull -e POSTGRES_DB=cull_test -p 127.0.0.1:55432:5432 postgres:17-alpine >/dev/null
	@echo "export CULL_TEST_DATABASE_URL=$(TEST_DB_URL)"

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

fmt:
	uv run ruff check --fix .
	uv run ruff format .

models: models/face_landmarker.task models/face_detection_yunet_2023mar.onnx

models/face_landmarker.task:
	mkdir -p models
	curl -fsSL -o $@ $(FACE_MODEL_URL)

models/face_detection_yunet_2023mar.onnx:
	mkdir -p models
	curl -fsSL -o $@ $(YUNET_URL)

# --- services (docker compose) -------------------------------------------------------------

COMPOSE := docker compose --project-directory . -f deploy/compose/compose.yaml

.env:
	cp .env.example .env
	@echo "created .env - set PHOTOS_DIR to your photo folder"

up: models .env
	$(COMPOSE) up -d --build --wait
	@echo "ui:  http://127.0.0.1:8080"
	@echo "api: http://127.0.0.1:8000/docs"
	@echo "grafana: http://127.0.0.1:3000"

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100

ps:
	$(COMPOSE) ps -a

# Report on folders exported from the UI; stays on this machine (out/ is gitignored).
eval:
	@mkdir -p out
	@# Write to a temp file and keep it only on success: a failed run must not exit 0 or
	@# blank today's earlier report.
	$(COMPOSE) exec -T api python -m cull.evaluation db > out/.eval.tmp \
		&& mv out/.eval.tmp out/eval-$$(date +%Y-%m-%d).md \
		&& cat out/eval-$$(date +%Y-%m-%d).md

# --- ui (Vue) ----------------------------------------------------------------------------------
# Runs on Node 22 LTS via npx, whatever Node the machine has (the toolchain needs >=22.18).

NODE22 := npx -y -p node@22 --

ui-install:
	cd ui && $(NODE22) npm ci

ui-dev:
	cd ui && $(NODE22) npm run dev

ui-test:
	cd ui && $(NODE22) npm run check && $(NODE22) npm run type-check && $(NODE22) npm test
