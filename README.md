# End-to-End ML Model Processing & Serving Pipeline

## Architecture Overview

This system provides a complete Kubernetes-native ML pipeline that automates:
- Model ingestion from URLs
- Format conversion (llama.cpp compatible)
- Model quantization (GGUF format)
- Performance benchmarking
- Automated serving deployment

### Components

1. **FastAPI Control Plane** (`fastapi-service/`)
   - REST API gateway for triggering workflows and deployments
   - Endpoints: `/process-model`, `/deploy-model`
   
2. **Argo Workflows** (`workflow-steps/`, `manifests/argo/`)
   - Automated pipeline: Fetch → Format → Quantize → Benchmark
   - Each step runs in isolated containers
   
3. **MinIO** (`manifests/minio/`)
   - Object storage for model artifacts and quantized files
   
4. **PostgreSQL** (`manifests/postgres/`)
   - Metadata storage for benchmark results and model info
   
5. **Kopf Operator** (`operator/`)
   - Custom controller watching ModelDeployment CRDs
   - Deploys llama-serve runtimes automatically
   
6. **llama-serve Runtime** (`llama-serve/`)
   - Serves quantized models via HTTP API
   
7. **Istio** (`manifests/istio/`)
   - External access control and routing

## Quick Start

### 1. Create k3d Cluster with Local Registry
```bash
make cluster-setup
make cluster_setup_info
```

### 2. Install Core Components
```bash
make install_istio
make install_argo
make install_minio
make install_postgres
```

### 3. Setup MinIO Buckets
```bash
make setup_minio_buckets
```

### 4. Build and Push All Images
```bash
make build_all
make push_all
```

### 5. Deploy All Services
```bash
make deploy_crd
make deploy_operator
make deploy_fastapi
make deploy_istio_gateway
```

### 6. Register Argo Workflow Template
```bash
make register_workflow
```

## Usage

### Process a Model
```bash
curl -X POST http://localhost:8080/process-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_url": "https://huggingface.co/meta-llama/Llama-2-7b/resolve/main/consolidated.00.pth",
    "quantization": "Q4_1"
  }'
```

### Deploy a Model
```bash
curl -X POST http://localhost:8080/deploy-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_name": "llama-7b",
    "quant_file": "llama-7b.Q4_1.gguf"
  }'
```

## Directory Structure

```
.
├── workflow-steps/          # Argo Workflow step containers
│   ├── fetch/              # Download models
│   ├── format/             # Convert to llama.cpp format
│   ├── quantize/           # Quantize to GGUF
│   └── benchmark/          # Run performance tests
├── fastapi-service/        # API Gateway service
├── operator/               # Kopf operator for ModelDeployment
├── llama-serve/            # Model serving runtime
├── manifests/              # Kubernetes manifests
│   ├── argo/              # Workflow templates
│   ├── istio/             # Gateway/VirtualService
│   ├── minio/             # MinIO setup
│   ├── postgres/          # PostgreSQL deployment
│   └── crd/               # Custom Resource Definitions
└── scripts/                # Build and utility scripts
```

## Development Workflow

1. **Modify workflow steps** in `workflow-steps/`
2. **Rebuild images**: `make build_all`
3. **Push to registry**: `make push_all`
4. **Update workflow**: `make register_workflow`
5. **Test via API**: Use FastAPI endpoints

## Cleanup

```bash
make cleanup
make cluster-delete
```
