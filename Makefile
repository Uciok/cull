.PHONY: install test lint fmt models

FACE_MODEL_URL := https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
YUNET_URL := https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx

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

models: models/face_landmarker.task models/face_detection_yunet_2023mar.onnx

models/face_landmarker.task:
	mkdir -p models
	curl -fsSL -o $@ $(FACE_MODEL_URL)

models/face_detection_yunet_2023mar.onnx:
	mkdir -p models
	curl -fsSL -o $@ $(YUNET_URL)
