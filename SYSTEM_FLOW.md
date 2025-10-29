# ML Pipeline - Complete System Flow Explanation

## 🏗️ Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          USER / CLIENT                                   │
│                         (curl, web app)                                  │
└────────────────────────────────┬────────────────────────────────────────┘
                                 │ HTTP POST
                                 ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                      FASTAPI SERVICE (Port 8080)                         │
│  ┌───────────────────────────────────────────────────────────────────┐  │
│  │  • /process-model  - Submit workflow                              │  │
│  │  • /deploy-model   - Deploy serving runtime                       │  │
│  │  • /workflow/{id}  - Check status                                 │  │
│  │  • /deployments    - List deployments                             │  │
│  └───────────────────────────────────────────────────────────────────┘  │
└────────────┬─────────────────────────────────┬──────────────────────────┘
             │                                 │
             │ Creates Workflow                │ Creates CRD
             ▼                                 ▼
┌──────────────────────────────┐   ┌──────────────────────────────────────┐
│   ARGO WORKFLOWS             │   │  MODELDEPLOYMENT CRD                 │
│   (Workflow Orchestration)   │   │  (Custom Resource)                   │
└──────────┬───────────────────┘   └──────────┬───────────────────────────┘
           │                                  │ Watches
           │ Executes 4-Step DAG              │
           ▼                                  ▼
┌──────────────────────────────────────┐   ┌─────────────────────────────┐
│        WORKFLOW STEPS (Pods)         │   │   KOPF OPERATOR             │
│                                      │   │   (Python Controller)        │
│  ┌────────────────────────────────┐ │   └──────────┬──────────────────┘
│  │ 1. FETCH                       │ │              │ Creates Resources
│  │  ├─ Download model from URL    │ │              ▼
│  │  └─ Upload to MinIO            │ │   ┌─────────────────────────────┐
│  └────────────────────────────────┘ │   │  LLAMA-SERVE DEPLOYMENT     │
│           │                          │   │  (Model Inference Runtime)  │
│           ▼                          │   └─────────────────────────────┘
│  ┌────────────────────────────────┐ │
│  │ 2. FORMAT                      │ │
│  │  ├─ Download from MinIO        │ │   ┌─────────────────────────────┐
│  │  ├─ Convert to GGML format     │ │   │        MINIO                │
│  │  └─ Upload to MinIO            │ │   │   (Object Storage)          │
│  └────────────────────────────────┘ │   │                             │
│           │                          │   │  Buckets:                   │
│           ▼                          │   │   ├─ raw/                   │
│  ┌────────────────────────────────┐ │   │   ├─ formatted/             │
│  │ 3. QUANTIZE                    │◄┼───┤   └─ quantized/             │
│  │  ├─ Download from MinIO        │ │   └─────────────────────────────┘
│  │  ├─ Quantize to GGUF           │ │
│  │  └─ Upload to MinIO            │ │
│  └────────────────────────────────┘ │   ┌─────────────────────────────┐
│           │                          │   │      POSTGRESQL             │
│           ▼                          │   │   (Benchmark Results)       │
│  ┌────────────────────────────────┐ │   │                             │
│  │ 4. BENCHMARK                   │ │   │  Table: model_benchmarks    │
│  │  ├─ Download from MinIO        │─┼───►  ├─ model_name              │
│  │  ├─ Run performance tests      │ │   │  ├─ quantization_type       │
│  │  └─ Store results in PostgreSQL│ │   │  ├─ tokens_per_second       │
│  └────────────────────────────────┘ │   │  ├─ perplexity              │
└──────────────────────────────────────┘   │  └─ timestamp               │
                                           └─────────────────────────────┘
```

## 📋 Detailed Component Breakdown

### 1️⃣ **FastAPI Service** (Control Plane)
**Location**: `/home/ML_pipeline/fastapi-service/main.py`
**Purpose**: REST API gateway for the entire pipeline

**How it works**:
1. **Receives HTTP requests** from users
2. **Validates** input parameters (model URL, name, quantization types)
3. **Creates Kubernetes resources**:
   - For `/process-model`: Creates an Argo Workflow object
   - For `/deploy-model`: Creates a ModelDeployment CRD
4. **Returns** tracking information to user

**Key Code**:
```python
async def submit_argo_workflow(params: dict) -> dict:
    # Creates a Workflow object referencing the WorkflowTemplate
    workflow = {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Workflow",
        "spec": {
            "workflowTemplateRef": {"name": "model-processing-pipeline"},
            "arguments": {"parameters": [
                {"name": "model-url", "value": params["model_url"]},
                {"name": "model-name", "value": params["model_name"]},
                ...
            ]}
        }
    }
    # Submits to Kubernetes API
    result = api_instance.create_namespaced_custom_object(...)
```

---

### 2️⃣ **Argo Workflows** (Orchestration Engine)
**Location**: `/home/ML_pipeline/manifests/argo/workflow-template.yaml`
**Purpose**: Orchestrates the 4-step processing pipeline as a DAG

**How it works**:
1. **WorkflowTemplate** defines the pipeline structure
2. When FastAPI creates a **Workflow** instance, Argo:
   - Creates a **Pod for each step**
   - Passes parameters between steps
   - Manages execution order (DAG)
   - Handles retries and failures

**Step Dependencies**:
```yaml
steps:
  - - name: fetch          # Step 1: Runs first
  - - name: format         # Step 2: Waits for fetch
      arguments:
        parameters:
          - name: input-path
            value: "{{steps.fetch.outputs.parameters.minio-path}}"  # Uses fetch output
  - - name: quantize       # Step 3: Waits for format
      arguments:
        parameters:
          - name: input-path
            value: "{{steps.format.outputs.parameters.output-path}}" # Uses format output
  - - name: benchmark      # Step 4: Waits for quantize
```

---

### 3️⃣ **Workflow Step 1: FETCH**
**Location**: `/home/ML_pipeline/workflow-steps/fetch/fetch.py`
**Purpose**: Downloads model from external URL and uploads to MinIO

**How it works**:
```python
1. Download file from URL (using requests library)
   └─> Streams data in chunks to avoid memory issues
   
2. Initialize MinIO client
   └─> Connects to minio.default.svc.cluster.local:9000
   
3. Create bucket if needed
   └─> Ensures "models" bucket exists
   
4. Upload to MinIO
   └─> Stores at: raw/{model_name}/{filename}
   
5. Write output metadata
   └─> Creates /tmp/minio_path.txt for next step
```

**Output**: MinIO path like `raw/tinyllama/model.bin`

---

### 4️⃣ **Workflow Step 2: FORMAT**
**Location**: `/home/ML_pipeline/workflow-steps/format/format.py`
**Purpose**: Converts model to llama.cpp compatible GGML format

**How it works**:
```python
1. Read input from previous step
   └─> Gets MinIO path from Argo parameter
   
2. Download from MinIO
   └─> minio_client.fget_object(bucket, input_path, local_file)
   
3. Convert to GGML format
   └─> In production: runs llama.cpp/convert.py
   └─> Converts PyTorch/HF → GGML F16 format
   
4. Upload converted model
   └─> Stores at: formatted/{model_name}/{model}.ggml.f16.bin
   
5. Write output path
   └─> Creates /tmp/output_path.txt for next step
```

**Output**: MinIO path like `formatted/tinyllama/tinyllama.ggml.f16.bin`

---

### 5️⃣ **Workflow Step 3: QUANTIZE**
**Location**: `/home/ML_pipeline/workflow-steps/quantize/quantize.py`
**Purpose**: Quantizes model to smaller GGUF format for efficient inference

**How it works**:
```python
1. Download formatted model from MinIO
   
2. Run quantization
   └─> In production: ./llama.cpp/quantize input output Q4_0
   └─> Reduces precision: FP16 → 4-bit integers
   └─> Reduces size by ~75% with minimal quality loss
   
3. Upload quantized model
   └─> Stores at: quantized/{model_name}/{model}.Q4_0.gguf
   
4. Record metadata
   └─> Filename, size, quantization type
```

**Quantization Types**:
- **Q4_0**: 4-bit, fastest, smallest
- **Q5_0**: 5-bit, balanced
- **Q8_0**: 8-bit, highest quality
- **Q2_K - Q6_K**: K-means based variants

**Output**: MinIO path like `quantized/tinyllama/tinyllama.Q4_0.gguf`

---

### 6️⃣ **Workflow Step 4: BENCHMARK**
**Location**: `/home/ML_pipeline/workflow-steps/benchmark/benchmark.py`
**Purpose**: Tests model performance and stores results in PostgreSQL

**How it works**:
```python
1. Download quantized model from MinIO
   
2. Run benchmarks
   └─> Load model and measure:
       • Load time (seconds)
       • Inference speed (tokens/second)
       • Memory usage (MB)
       • Perplexity (quality metric)
   
3. Connect to PostgreSQL
   └─> postgres.default.svc.cluster.local:5432
   
4. Store results
   └─> INSERT INTO model_benchmarks (
         model_name, quantization_type, 
         tokens_per_second, perplexity, ...
       )
   
5. Write completion status
   └─> Creates /tmp/status.txt
```

**PostgreSQL Schema**:
```sql
CREATE TABLE model_benchmarks (
    id SERIAL PRIMARY KEY,
    model_name VARCHAR(255),
    quantization_type VARCHAR(50),
    model_size_mb FLOAT,
    tokens_per_second FLOAT,
    perplexity FLOAT,
    timestamp TIMESTAMP
);
```

---

### 7️⃣ **Kopf Operator** (Deployment Controller)
**Location**: `/home/ML_pipeline/operator/operator.py`
**Purpose**: Watches ModelDeployment CRDs and creates serving infrastructure

**How it works**:
```python
# Kopf framework provides decorators for K8s events
@kopf.on.create('mlpipeline.example.com', 'v1', 'modeldeployments')
def create_deployment(spec, name, namespace, **kwargs):
    # 1. Extract spec from CRD
    model_name = spec['modelName']
    quant_file = spec['quantFile']  # e.g., quantized/tinyllama/tinyllama.Q4_0.gguf
    
    # 2. Verify model exists in MinIO
    minio_client.stat_object(bucket, quant_file)
    
    # 3. Create Kubernetes Deployment
    deployment = V1Deployment(
        spec=V1DeploymentSpec(
            replicas=spec['replicas'],
            template=V1PodTemplateSpec(
                spec=V1PodSpec(
                    containers=[V1Container(
                        name="llama-serve",
                        image="localhost:5000/ml-pipeline-llama-serve:latest",
                        env=[
                            {"name": "MODEL_NAME", "value": model_name},
                            {"name": "QUANT_FILE", "value": quant_file},
                            {"name": "MINIO_ENDPOINT", "value": "minio..."},
                        ]
                    )]
                )
            )
        )
    )
    api.create_namespaced_deployment(namespace, deployment)
    
    # 4. Create Kubernetes Service
    service = V1Service(
        spec=V1ServiceSpec(
            selector={"app": f"llama-serve-{model_name}"},
            ports=[V1ServicePort(port=8000)]
        )
    )
    api.create_namespaced_service(namespace, service)
    
    # 5. Return status to update CRD
    return {'phase': 'Running', 'endpoint': f'http://llama-serve-{model_name}:8000'}
```

**Operator Lifecycle**:
```
User creates CRD → Operator detects change → Operator creates Deployment/Service
User updates CRD → Operator detects change → Operator scales replicas
User deletes CRD → Operator detects change → Operator cleans up resources
```

---

### 8️⃣ **MinIO** (Object Storage)
**Purpose**: S3-compatible storage for model files at each stage

**Bucket Structure**:
```
models/
├── raw/
│   └── tinyllama/
│       └── model.bin              (original download)
├── formatted/
│   └── tinyllama/
│       └── tinyllama.ggml.f16.bin (GGML format)
└── quantized/
    └── tinyllama/
        ├── tinyllama.Q4_0.gguf    (4-bit quantized)
        └── tinyllama.Q8_0.gguf    (8-bit quantized)
```

**How it works**:
- Simple pod running `minio/minio` Docker image
- Exposed as ClusterIP service on port 9000
- Accessed via MinIO Python client SDK
- Credentials: `minioadmin` / `minioadmin`

---

### 9️⃣ **PostgreSQL** (Benchmark Database)
**Purpose**: Stores model performance metrics

**How it works**:
1. **Initialization**: ConfigMap contains `init.sql` to create database
2. **Storage**: PersistentVolumeClaim for data persistence
3. **Access**: Exposed as service on port 5432
4. **Schema**: `model_benchmarks` table with performance metrics

**Querying Results**:
```bash
kubectl exec -it postgres-pod -- psql -U postgres -d ml_pipeline
SELECT model_name, quantization_type, tokens_per_second, perplexity 
FROM model_benchmarks 
ORDER BY timestamp DESC;
```

---

## 🔄 Complete End-to-End Flow

### Example: Processing TinyLlama Model

**1. User Submits Request**:
```bash
curl -X POST http://localhost:9090/process-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_name": "tinyllama",
    "model_url": "https://huggingface.co/TinyLlama/model.bin",
    "quantization": "Q4_0"
  }'
```

**2. FastAPI Creates Workflow**:
```yaml
apiVersion: argoproj.io/v1alpha1
kind: Workflow
metadata:
  generateName: model-pipeline-tinyllama-
  namespace: argo
spec:
  workflowTemplateRef:
    name: model-processing-pipeline
  arguments:
    parameters:
    - name: model-url
      value: "https://huggingface.co/TinyLlama/model.bin"
    - name: model-name
      value: "tinyllama"
    - name: quantization
      value: "Q4_0"
```

**3. Argo Executes Pipeline**:
```
Pod: fetch-pod
├─> Downloads model.bin (1.5 GB)
├─> Uploads to MinIO: raw/tinyllama/model.bin
└─> Outputs: {"minio_path": "raw/tinyllama/model.bin"}

Pod: format-pod
├─> Reads input: "raw/tinyllama/model.bin"
├─> Downloads from MinIO
├─> Converts to GGML F16 format
├─> Uploads to MinIO: formatted/tinyllama/tinyllama.ggml.f16.bin
└─> Outputs: {"output_path": "formatted/tinyllama/tinyllama.ggml.f16.bin"}

Pod: quantize-pod
├─> Reads input: "formatted/tinyllama/tinyllama.ggml.f16.bin"
├─> Downloads from MinIO
├─> Quantizes to Q4_0 (reduces to ~400 MB)
├─> Uploads to MinIO: quantized/tinyllama/tinyllama.Q4_0.gguf
└─> Outputs: {"output_path": "quantized/tinyllama/tinyllama.Q4_0.gguf"}

Pod: benchmark-pod
├─> Reads input: "quantized/tinyllama/tinyllama.Q4_0.gguf"
├─> Downloads from MinIO
├─> Runs inference benchmarks
│   • Load time: 2.3s
│   • Speed: 45.3 tokens/sec
│   • Memory: 480 MB
│   • Perplexity: 5.67
├─> Connects to PostgreSQL
├─> INSERTs benchmark results
└─> Outputs: {"status": "success"}
```

**4. User Deploys Model**:
```bash
curl -X POST http://localhost:9090/deploy-model \
  -d '{
    "model_name": "tinyllama",
    "quant_file": "quantized/tinyllama/tinyllama.Q4_0.gguf",
    "replicas": 2
  }'
```

**5. Operator Creates Serving Runtime**:
```
FastAPI creates CRD:
apiVersion: mlpipeline.example.com/v1
kind: ModelDeployment
metadata:
  name: model-tinyllama
spec:
  modelName: tinyllama
  quantFile: quantized/tinyllama/tinyllama.Q4_0.gguf
  replicas: 2

Operator watches CRD → Creates:
├─> Deployment: llama-serve-tinyllama (2 replicas)
└─> Service: llama-serve-tinyllama:8000

Each Pod:
├─> Downloads model from MinIO at startup
├─> Loads model into llama.cpp
└─> Exposes inference API on port 8000
```

**6. User Queries Model**:
```bash
kubectl port-forward svc/llama-serve-tinyllama 8000:8000

curl -X POST http://localhost:8000/v1/completions \
  -d '{"prompt": "Once upon a time", "max_tokens": 50}'
```

---

## 🔑 Key Technologies

| Component | Technology | Purpose |
|-----------|-----------|---------|
| API Gateway | **FastAPI** | REST endpoints, request validation |
| Orchestration | **Argo Workflows** | DAG execution, step dependencies |
| Object Storage | **MinIO** | S3-compatible model storage |
| Database | **PostgreSQL** | Benchmark results storage |
| Operator | **Kopf** | Kubernetes controller framework |
| Inference | **llama.cpp** | Efficient LLM inference |
| Container Runtime | **Docker** | Image builds |
| Kubernetes | **k3d** | Local k8s cluster |
| Registry | **Docker Registry** | Local image storage |

---

## 🎯 Design Patterns

### 1. **Separation of Concerns**
- **FastAPI**: User interface layer
- **Argo**: Workflow execution layer
- **Operator**: Deployment automation layer
- **MinIO**: Storage layer
- **PostgreSQL**: Persistence layer

### 2. **Event-Driven Architecture**
- Operator watches CRDs and reacts to changes
- Kubernetes controllers reconcile desired vs actual state
- Workflows emit events tracked by Argo

### 3. **Declarative Configuration**
- Users declare desired state (CRD spec)
- Operator ensures actual state matches desired state
- No imperative commands needed

### 4. **Microservices Pattern**
- Each workflow step is isolated container
- Services communicate via well-defined interfaces
- Easy to update individual components

### 5. **GitOps-Ready**
- All configs stored as YAML manifests
- Can be version controlled
- Reproducible deployments

---

## 🚀 Why This Architecture?

**Scalability**: 
- Argo can run 100s of workflows in parallel
- Operator can manage 100s of model deployments
- MinIO scales horizontally

**Reliability**:
- Each step isolated in own pod
- Failed steps auto-retry
- Kubernetes self-healing

**Maintainability**:
- Clear separation of concerns
- Each component independently testable
- Easy to swap implementations

**Observability**:
- Argo UI shows workflow progress
- Kubernetes logs for debugging
- PostgreSQL stores metrics history

---

## 📊 Data Flow Summary

```
External Model → MinIO (raw) → MinIO (formatted) → MinIO (quantized) → PostgreSQL (metrics)
                                                   ↓
                                            Serving Runtime
                                                   ↓
                                            Inference Requests
```

This is a **production-grade ML model processing pipeline** with:
✅ Automated orchestration
✅ Model versioning and storage
✅ Performance benchmarking
✅ Automated deployment
✅ Scalable inference serving
✅ Full observability

