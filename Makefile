# ML Pipeline Makefile
# Complete automation for ML model processing and serving pipeline

.PHONY: help
help: ## Show this help message
	@echo "ML Pipeline - Available Commands:"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-25s\033[0m %s\n", $$1, $$2}'

# ====================
# Cluster Management
# ====================

cluster-setup: ## Create k3d cluster with local registry
	k3d registry create local-reg-for-ml --port 5000 || true
	k3d cluster create ml-cluster --servers 1 --agents 1 --registry-use k3d-local-reg-for-ml:5000 --k3s-arg "--disable=traefik@server:0"
	@echo "✓ Cluster created successfully"

cluster_setup_info: ## Display cluster information
	kubectl cluster-info
	@echo ""
	@echo "Docker containers:"
	docker ps

cluster-delete: ## Delete k3d cluster and registry
	k3d cluster delete ml-cluster
	k3d registry delete k3d-local-reg-for-ml
	@echo "✓ Cluster and registry deleted"

# ====================
# Core Infrastructure
# ====================

install_argo: ## Install Argo Workflows
	kubectl create namespace argo || true
	kubectl apply -n argo -f https://raw.githubusercontent.com/argoproj/argo-workflows/stable/manifests/install.yaml
	@echo "Waiting for Argo to be ready..."
	kubectl wait --for=condition=available deployment/argo-server -n argo --timeout=300s
	@echo "✓ Argo Workflows installed"

argo_ui: ## Port-forward Argo UI (blocking)
	@echo "Argo UI available at: http://localhost:2746"
	kubectl -n argo port-forward deployment/argo-server 2746:2746

install_istio: ## Install Istio service mesh
	kubectl create namespace istio-system || true
	helm repo add istio https://istio-release.storage.googleapis.com/charts || true
	helm repo update
	helm install istio-base istio/base -n istio-system --wait
	helm install istiod istio/istiod -n istio-system --wait
	helm install istio-ingressgateway istio/gateway -n istio-system --wait
	@echo "✓ Istio installed"

install_minio: ## Install MinIO object storage
	kubectl create namespace minio || true
	helm repo add minio https://charts.min.io/ || true
	helm repo update
	helm install my-minio minio/minio -n minio --set accessKey=myaccesskey,secretKey=mysecretkey,persistence.enabled=false
	@echo "Waiting for MinIO to be ready..."
	kubectl wait --for=condition=ready pod -l app=minio -n minio --timeout=300s
	@echo "✓ MinIO installed"

minio_ui: ## Port-forward MinIO console (blocking)
	@echo "MinIO Console available at: http://localhost:9000"
	@echo "Credentials: myaccesskey / mysecretkey"
	kubectl -n minio port-forward svc/my-minio 9000:9000

setup_minio_buckets: ## Initialize MinIO buckets
	kubectl apply -f manifests/minio/setup-job.yaml
	kubectl wait --for=condition=complete job/minio-setup -n minio --timeout=120s
	@echo "✓ MinIO buckets configured"

install_postgres: ## Install PostgreSQL database
	kubectl apply -f manifests/postgres/postgres.yaml
	@echo "Waiting for PostgreSQL to be ready..."
	kubectl wait --for=condition=ready pod -l app=postgres --timeout=300s
	@echo "✓ PostgreSQL installed"

install_all: cluster-setup install_istio install_argo install_minio install_postgres setup_minio_buckets ## Install all infrastructure components
	@echo ""
	@echo "========================================="
	@echo "✓ All infrastructure installed!"
	@echo "========================================="

# ====================
# Build & Push Images
# ====================

build_all: ## Build all Docker images
	@chmod +x scripts/build-all.sh
	./scripts/build-all.sh

build_fetch: ## Build fetch step image
	docker build -t k3d-local-reg-for-ml:5000/ml-pipeline-fetch:latest workflow-steps/fetch
	docker push k3d-local-reg-for-ml:5000/ml-pipeline-fetch:latest

build_format: ## Build format step image
	docker build -t k3d-local-reg-for-ml:5000/ml-pipeline-format:latest workflow-steps/format
	docker push k3d-local-reg-for-ml:5000/ml-pipeline-format:latest

build_quantize: ## Build quantize step image
	docker build -t k3d-local-reg-for-ml:5000/ml-pipeline-quantize:latest workflow-steps/quantize
	docker push k3d-local-reg-for-ml:5000/ml-pipeline-quantize:latest

build_benchmark: ## Build benchmark step image
	docker build -t k3d-local-reg-for-ml:5000/ml-pipeline-benchmark:latest workflow-steps/benchmark
	docker push k3d-local-reg-for-ml:5000/ml-pipeline-benchmark:latest

build_fastapi: ## Build FastAPI service image
	docker build -t k3d-local-reg-for-ml:5000/ml-pipeline-fastapi:latest fastapi-service
	docker push k3d-local-reg-for-ml:5000/ml-pipeline-fastapi:latest

build_operator: ## Build operator image
	docker build -t k3d-local-reg-for-ml:5000/ml-pipeline-operator:latest operator
	docker push k3d-local-reg-for-ml:5000/ml-pipeline-operator:latest

build_serve: ## Build llama-serve runtime image
	docker build -t k3d-local-reg-for-ml:5000/ml-pipeline-llama-serve:latest llama-serve
	docker push k3d-local-reg-for-ml:5000/ml-pipeline-llama-serve:latest

list_images: ## List all images in local registry
	@echo "Images in k3d registry:"
	@curl -s http://localhost:5000/v2/_catalog | jq '.'

# ====================
# Deploy Components
# ====================

deploy_crd: ## Deploy ModelDeployment CRD
	kubectl apply -f manifests/crd/modeldeployment-crd.yaml
	@echo "✓ CRD deployed"

deploy_operator: ## Deploy Kopf operator
	kubectl apply -f operator/deployment.yaml
	kubectl wait --for=condition=available deployment/ml-pipeline-operator --timeout=180s
	@echo "✓ Operator deployed"

deploy_fastapi: ## Deploy FastAPI service
	kubectl apply -f fastapi-service/deployment.yaml
	kubectl wait --for=condition=available deployment/fastapi-service --timeout=180s
	@echo "✓ FastAPI service deployed"

deploy_istio_gateway: ## Deploy Istio gateway and routing
	kubectl apply -f manifests/istio/gateway.yaml
	kubectl apply -f manifests/istio/destination-rules.yaml
	@echo "✓ Istio networking configured"

register_workflow: ## Register Argo workflow template
	kubectl apply -f manifests/argo/rbac.yaml
	kubectl apply -f manifests/argo/workflow-template.yaml
	@echo "✓ Workflow template registered"

deploy_all: ## Deploy all application components
	@chmod +x scripts/deploy-all.sh
	./scripts/deploy-all.sh

# ====================
# Operations
# ====================

status: ## Show status of all components
	@echo "=== PostgreSQL ==="
	kubectl get pods -l app=postgres
	@echo ""
	@echo "=== Operator ==="
	kubectl get pods -l app=ml-pipeline-operator
	@echo ""
	@echo "=== FastAPI Service ==="
	kubectl get pods -l app=fastapi-service
	@echo ""
	@echo "=== Argo Workflows ==="
	kubectl get workflowtemplates -n argo
	@echo ""
	@echo "=== Model Deployments ==="
	kubectl get modeldeployments
	@echo ""
	@echo "=== Model Services ==="
	kubectl get svc | grep llama-serve || echo "No model services deployed"

logs_operator: ## Show operator logs
	kubectl logs -l app=ml-pipeline-operator -f

logs_fastapi: ## Show FastAPI service logs
	kubectl logs -l app=fastapi-service -f

logs_postgres: ## Show PostgreSQL logs
	kubectl logs -l app=postgres

port_forward_fastapi: ## Port-forward FastAPI service (blocking)
	@echo "FastAPI available at: http://localhost:8080"
	kubectl port-forward svc/fastapi-service 8080:8080

# ====================
# Testing
# ====================

test: ## Run pipeline tests
	@chmod +x scripts/test-pipeline.sh
	./scripts/test-pipeline.sh

test_port_forward: ## Setup port-forward and run tests (use in separate terminal)
	@echo "Setting up port-forward for testing..."
	kubectl port-forward svc/fastapi-service 8080:8080

# ====================
# Cleanup
# ====================

cleanup: ## Remove all deployed resources
	@chmod +x scripts/cleanup.sh
	./scripts/cleanup.sh

cleanup_workflows: ## Delete all workflows
	kubectl delete workflows --all -n argo

cleanup_deployments: ## Delete all model deployments
	kubectl delete modeldeployments --all

full_reset: cleanup cluster-delete ## Complete cleanup and cluster deletion
	@echo "✓ Full reset complete"

# ====================
# Development
# ====================

rebuild_deploy: build_all deploy_all ## Rebuild images and redeploy everything

restart_operator: ## Restart operator pod
	kubectl rollout restart deployment/ml-pipeline-operator
	kubectl rollout status deployment/ml-pipeline-operator

restart_fastapi: ## Restart FastAPI service
	kubectl rollout restart deployment/fastapi-service
	kubectl rollout status deployment/fastapi-service

# ====================
# Quick Start
# ====================

quick_start: install_all build_all deploy_all ## Complete setup from scratch
	@echo ""
	@echo "========================================="
	@echo "✓ Quick start complete!"
	@echo "========================================="
	@echo ""
	@echo "Run 'make port_forward_fastapi' to access the API"
	@echo "Then run 'make test' in another terminal"



