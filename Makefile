.PHONY: install test test-db lint fmt models up down logs ps eval ui-install ui-dev ui-test \
	k8s-tools k8s-check k8s-demo-photos k8s-vm k8s-provision k8s-deploy k8s-up k8s-down k8s-status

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

# --- k3s demo (M6, ADR 0012): Lima VM -> Ansible (k3s) -> OpenTofu (Helm releases) ----------
# Throwaway: `make k8s-up` builds it all, `make k8s-down` removes it. Daily work stays on compose.

K8S_DIR := out/k8s
KUBECONFIG_K8S := $(CURDIR)/$(K8S_DIR)/kubeconfig
DEMO_PHOTOS := $(CURDIR)/out/demo-photos
# Your own folder with PHOTOS_DIR=/path make k8s-up; otherwise the generated demo set.
K8S_PHOTOS := $(if $(PHOTOS_DIR),$(PHOTOS_DIR),$(DEMO_PHOTOS))

k8s-tools:
	brew install lima ansible opentofu helm kubeconform ansible-lint
	@infra/check-tools.sh && echo "k8s tools ok"

k8s-check:
	@infra/check-tools.sh

k8s-demo-photos:
	uv run python -m cull.evaluation demo-set --out "$(DEMO_PHOTOS)"

# Creates the VM on first run, starts it otherwise. The mounts are fixed at creation time:
# change PHOTOS_DIR with `make k8s-down` first.
k8s-vm: k8s-check models
	@if limactl list -q 2>/dev/null | grep -qx cull; then \
		limactl start --tty=false cull; \
	else \
		limactl start --tty=false --name=cull \
			--param=photos="$(K8S_PHOTOS)" --param=models="$(CURDIR)/models" \
			infra/lima/cull.yaml; \
	fi

# Installs k3s in the VM and writes $(K8S_DIR)/kubeconfig. Idempotent.
k8s-provision:
	cd infra/ansible && ANSIBLE_PYTHON_WARNINGS=ignore ansible-playbook site.yml

# cull, Prometheus and Grafana as Helm releases (images pinned in infra/tofu/images.auto.tfvars).
k8s-deploy:
	tofu -chdir=infra/tofu init -input=false
	@tofu -chdir=infra/tofu apply -input=false -auto-approve || { \
		echo; echo "apply failed. Pods:"; KUBECONFIG=$(KUBECONFIG_K8S) kubectl -n cull get pods; \
		echo "ImagePullBackOff? The GHCR packages cull and cull-ui must be public (README)."; \
		exit 1; }

# The whole demo: demo photos (unless PHOTOS_DIR is set) -> VM -> k3s -> cull + observability.
k8s-up: k8s-check
	@if [ -z "$(PHOTOS_DIR)" ]; then $(MAKE) --no-print-directory k8s-demo-photos; fi
	@$(MAKE) --no-print-directory k8s-vm k8s-provision k8s-deploy
	@echo "ui:      http://127.0.0.1:18080"
	@echo "grafana: http://127.0.0.1:13000"
	@echo "kubectl: export KUBECONFIG=$(KUBECONFIG_K8S)"

# Removes the VM with all its data, the kubeconfig and the OpenTofu state. Keeps caches.
k8s-down:
	-limactl delete --force cull
	rm -rf $(K8S_DIR) infra/tofu/terraform.tfstate infra/tofu/terraform.tfstate.backup

k8s-status:
	KUBECONFIG=$(KUBECONFIG_K8S) kubectl get pods -A

