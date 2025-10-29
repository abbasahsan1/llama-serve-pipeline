# Project Structure Overview

```
ML_pipeline/
├── Makefile                          # Main automation - all commands
├── README.md                         # Project overview
├── STEP_BY_STEP_GUIDE.md            # Detailed usage guide
│
├── workflow-steps/                   # Argo Workflow step containers
│   ├── fetch/                       # Step 1: Download models
│   │   ├── Dockerfile
│   │   ├── fetch.py
│   │   └── requirements.txt
│   ├── format/                      # Step 2: Format conversion
│   │   ├── Dockerfile
│   │   ├── format.py
│   │   └── requirements.txt
│   ├── quantize/                    # Step 3: Model quantization
│   │   ├── Dockerfile
│   │   ├── quantize.py
│   │   └── requirements.txt
│   └── benchmark/                   # Step 4: Performance testing
│       ├── Dockerfile
│       ├── benchmark.py
│       └── requirements.txt
│
├── fastapi-service/                 # REST API Gateway
│   ├── Dockerfile
│   ├── main.py                      # FastAPI application
│   ├── requirements.txt
│   └── deployment.yaml              # K8s deployment + RBAC
│
├── operator/                        # Kopf Custom Operator
│   ├── Dockerfile
│   ├── operator.py                  # ModelDeployment controller
│   ├── requirements.txt
│   └── deployment.yaml              # K8s deployment + RBAC
│
├── llama-serve/                     # Model Serving Runtime
│   ├── Dockerfile
│   ├── serve.py                     # HTTP inference server
│   └── requirements.txt
│
├── manifests/                       # Kubernetes manifests
│   ├── argo/
│   │   ├── workflow-template.yaml   # Complete workflow definition
│   │   └── rbac.yaml               # Service account & permissions
│   ├── istio/
│   │   ├── gateway.yaml            # External gateway config
│   │   └── destination-rules.yaml  # Traffic policies
│   ├── minio/
│   │   ├── setup-buckets.sh        # Bucket initialization
│   │   └── setup-job.yaml          # K8s job for setup
│   ├── postgres/
│   │   └── postgres.yaml           # Database + init scripts
│   └── crd/
│       └── modeldeployment-crd.yaml # Custom Resource Definition
│
└── scripts/                         # Automation scripts
    ├── build-all.sh                # Build all Docker images
    ├── deploy-all.sh               # Deploy all components
    ├── cleanup.sh                  # Remove all resources
    └── test-pipeline.sh            # End-to-end testing
```

## Component Interaction Flow

### Model Processing Pipeline
```
User Request
    ↓
FastAPI (/process-model)
    ↓
Argo Workflow
    ↓
┌─────────┬─────────┬──────────┬───────────┐
│  Fetch  │ Format  │ Quantize │ Benchmark │
└────┬────┴────┬────┴─────┬────┴─────┬─────┘
     ↓         ↓          ↓          ↓
  ┌──────────────────────────────────────┐
  │            MinIO Storage              │
  │  raw/ → formatted/ → quantized/      │
  └──────────────────────────────────────┘
                                   ↓
                         ┌──────────────────┐
                         │   PostgreSQL     │
                         │ (Benchmark Data) │
                         └──────────────────┘
```

### Model Deployment Flow
```
User Request
    ↓
FastAPI (/deploy-model)
    ↓
Create ModelDeployment CRD
    ↓
Kopf Operator (watches CRD)
    ↓
┌────────────────────────────────┐
│ 1. Verify model in MinIO       │
│ 2. Create Deployment            │
│ 3. Create Service               │
│ 4. Update CRD status            │
└────────────────────────────────┘
    ↓
┌────────────────────────────────┐
│    llama-serve Pod(s)          │
│  - Downloads model from MinIO  │
│  - Loads model into memory     │
│  - Exposes HTTP API            │
└────────────────────────────────┘
    ↓
Service: llama-serve-{model}
    ↓
(Optional) Istio VirtualService
```

## Key Technologies

- **k3d**: Lightweight Kubernetes for local development
- **Argo Workflows**: DAG-based workflow orchestration
- **Istio**: Service mesh for traffic management
- **MinIO**: S3-compatible object storage
- **PostgreSQL**: Relational database for metadata
- **FastAPI**: Modern Python web framework
- **Kopf**: Kubernetes operator framework
- **Docker**: Container runtime
- **Helm**: Kubernetes package manager

## Container Images

All images are stored in the k3d local registry: `k3d-local-reg-for-ml:5000`

1. `ml-pipeline-fetch:latest` - Model download container
2. `ml-pipeline-format:latest` - Format conversion container
3. `ml-pipeline-quantize:latest` - Quantization container
4. `ml-pipeline-benchmark:latest` - Benchmarking container
5. `ml-pipeline-fastapi:latest` - API gateway
6. `ml-pipeline-operator:latest` - Custom operator
7. `ml-pipeline-llama-serve:latest` - Model serving runtime

## Makefile Commands Summary

### Setup
- `make cluster-setup` - Create k3d cluster
- `make install_all` - Install all infrastructure
- `make quick_start` - Complete setup from scratch

### Build
- `make build_all` - Build all images
- `make build_fetch/format/quantize/benchmark` - Build specific step
- `make build_fastapi/operator/serve` - Build services

### Deploy
- `make deploy_all` - Deploy all components
- `make deploy_crd/operator/fastapi` - Deploy specific component
- `make register_workflow` - Register Argo template

### Operations
- `make status` - Show all component status
- `make logs_operator/fastapi` - View logs
- `make port_forward_fastapi` - Access API locally
- `make test` - Run end-to-end tests

### Cleanup
- `make cleanup` - Remove all resources
- `make full_reset` - Complete cleanup + cluster deletion

## Network Topology

```
External Access
      ↓
Istio IngressGateway (istio-system)
      ↓
VirtualService
      ↓
┌─────────────────────────────────────────┐
│           default namespace             │
│                                         │
│  FastAPI Service                        │
│    ↓                                    │
│  ModelDeployment CRDs                   │
│    ↓                                    │
│  llama-serve Services                   │
│                                         │
└─────────────────────────────────────────┘

┌─────────────────────────────────────────┐
│         argo namespace                  │
│                                         │
│  Argo Server                            │
│  Workflow Pods                          │
│                                         │
└─────────────────────────────────────────┘

┌─────────────────────────────────────────┐
│         minio namespace                 │
│                                         │
│  MinIO Service                          │
│  Buckets: models, artifacts             │
│                                         │
└─────────────────────────────────────────┘
```

## Data Flow

1. **Model Artifacts**: `User → FastAPI → Argo → MinIO → Operator → llama-serve`
2. **Metadata**: `Workflow → PostgreSQL → FastAPI (queries)`
3. **Traffic**: `External → Istio → FastAPI/Models`

## Storage Layout

### MinIO Buckets
```
models/
├── raw/                    # Original downloaded models
│   └── {model_name}/
│       └── model.bin
├── formatted/              # Converted models
│   └── {model_name}/
│       └── model.ggml.f16.bin
└── quantized/              # Quantized models (GGUF)
    └── {model_name}/
        └── model.Q4_1.gguf
```

### PostgreSQL Tables
```
ml_pipeline database
├── model_benchmarks        # Performance metrics
│   ├── model_name
│   ├── quantization_type
│   ├── tokens_per_second
│   └── ...
└── model_deployments       # Deployment tracking
    ├── deployment_name
    ├── model_name
    ├── status
    └── ...
```
