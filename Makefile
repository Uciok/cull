.PHONY: install test lint fmt models

FACE_MODEL_URL := https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task

install:
	uv sync

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

fmt:
	uv run ruff check --fix .
	uv run ruff format .

models: models/face_landmarker.task

models/face_landmarker.task:
	mkdir -p models
	curl -fsSL -o $@ $(FACE_MODEL_URL)
