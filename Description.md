# ML Pipeline System: Complete Technical Description

## System Purpose

This system automates the complete lifecycle of Large Language Model (LLM) processing and deployment. It takes a model from an external URL, transforms it through multiple processing stages, benchmarks its performance, and deploys it as a production-ready inference service—all without manual intervention.

The architecture solves three critical problems in ML operations:
1. **Automated Model Processing**: Converting models from various formats to optimized quantized formats
2. **Performance Validation**: Systematically benchmarking models before production deployment
3. **Dynamic Deployment**: Automatically provisioning serving infrastructure based on declarative specifications

---

## Architecture Components and Their Roles

### 1. FastAPI Service: The Control Plane

**Location**: `fastapi-service/main.py`

**Purpose**: Acts as the system's entry point and orchestration controller. It exposes a REST API that translates user intentions into Kubernetes resource creation.

**What It Does**:
The FastAPI service doesn't execute workflows or deploy models directly. Instead, it creates Kubernetes Custom Resources that other components watch and react to. This separation follows the Kubernetes operator pattern where the API server acts as a state store, and controllers reconcile actual state with desired state.

**Key Operations**:

1. **Workflow Submission** (`/process-model` endpoint):
   - Receives: Model URL, model name, quantization type
   - Validates: Input parameters conform to expected schema
   - Creates: An Argo `Workflow` resource in the `argo` namespace
   - Returns: Workflow identifier for status tracking

2. **Deployment Creation** (`/deploy-model` endpoint):
   - Receives: Model name, quantized file path in MinIO, replica count, resource requirements
   - Validates: Parameters and checks if referenced model exists
   - Creates: A `ModelDeployment` Custom Resource in the `default` namespace
   - Returns: Deployment identifier

3. **Status Querying**:
   - Queries Kubernetes API for Workflow or ModelDeployment status
   - Translates K8s status into user-friendly responses

**How It Connects**:
- **Input**: HTTP requests from users/applications
- **Output**: Creates Kubernetes resources via K8s API server
- **Dependencies**: Requires Kubernetes API access (via ServiceAccount with RBAC permissions)
- **Watched By**: Argo controller (for Workflows), Kopf operator (for ModelDeployments)

**Critical Design Decision**: The service is stateless. All state lives in Kubernetes as resources. This means the FastAPI service can crash and restart without losing track of ongoing operations—Kubernetes maintains the state.

---

### 2. Argo Workflows: The Pipeline Orchestrator

**Location**: `manifests/argo/workflow-template.yaml`

**Purpose**: Manages the execution of multi-step model processing pipelines as Directed Acyclic Graphs (DAGs). Argo doesn't process models itself—it schedules and monitors the execution of containerized steps.

**What It Does**:

Argo operates on two levels:

1. **WorkflowTemplate** (the blueprint):
   - Defines four processing steps: fetch, format, quantize, benchmark
   - Specifies dependencies between steps (each step waits for its predecessor)
   - Declares input parameters each step requires
   - Defines how output from one step becomes input to the next

2. **Workflow** (the execution instance):
   - Created by FastAPI when a user submits a processing request
   - References the WorkflowTemplate and provides concrete parameter values
   - Argo controller reads this Workflow resource and begins execution

**Execution Flow**:

When a Workflow is created:
1. Argo controller detects the new resource (via Kubernetes watch mechanism)
2. Reads the WorkflowTemplate referenced in the spec
3. Creates a Pod for the first step (`fetch-model`)
4. Monitors the Pod until completion
5. Extracts output parameters from files the Pod wrote (e.g., `/tmp/minio_path.txt`)
6. Creates a Pod for the second step (`format-model`), injecting outputs from step 1 as inputs
7. Repeats until all steps complete or one fails

**Parameter Passing Mechanism**:
```yaml
# Step 1 declares output
outputs:
  parameters:
    - name: minio-path
      valueFrom:
        path: /tmp/minio_path.txt  # Read from this file

# Step 2 receives it as input
inputs:
  parameters:
    - name: input-path
      value: "{{steps.fetch.outputs.parameters.minio-path}}"  # Argo substitution
```

This creates a data dependency chain: Step 2 cannot start until Step 1 writes the file, ensuring proper sequencing.

**How It Connects**:
- **Triggered By**: FastAPI creating Workflow resources
- **Creates**: Pods for each workflow step
- **Reads From**: WorkflowTemplate definitions
- **Writes To**: Workflow status (phase, start time, completion time, error messages)
- **Dependencies**: Kubernetes scheduler (for Pod placement), Container runtime (for executing step containers)

**Critical Design Decision**: Each step runs in isolation. Steps communicate only through MinIO (for model files) and Argo parameters (for metadata). This isolation means steps can be debugged, replaced, or scaled independently.

---

### 3. Workflow Step 1: Fetch

**Location**: `workflow-steps/fetch/fetch.py`

**Purpose**: Retrieves models from external sources and ingests them into the pipeline's storage system.

**What It Does**:

This is the pipeline's ingestion layer. It bridges external model sources (HuggingFace, S3 buckets, HTTP servers) with the internal MinIO storage.

**Execution Logic**:
1. Receives via command-line arguments:
   - `--model-url`: Where to download from
   - `--model-name`: Identifier for this model
   - `--minio-endpoint`: Where to upload
   - `--bucket`: Which MinIO bucket to use

2. **Download Phase**:
   - Makes HTTP GET request with streaming enabled
   - Writes chunks to `/tmp/{filename}` to handle large files (multi-GB models)
   - Tracks progress by comparing downloaded bytes to Content-Length header

3. **Upload Phase**:
   - Initializes MinIO client (S3-compatible SDK)
   - Checks if target bucket exists, creates if needed
   - Uploads file to MinIO at path `raw/{model_name}/{filename}`
   - Uses `fput_object()` which handles multipart uploads automatically for large files

4. **Metadata Generation**:
   - Writes `/tmp/minio_path.txt` containing the uploaded object path
   - This file is read by Argo to pass the path to the next step

**Why This Design**:
- **Streaming**: Avoids loading entire model into memory (critical for 10GB+ models)
- **MinIO Path Structure**: `raw/{model_name}/` organizes models by name, enabling multiple versions
- **File-Based Output**: Argo's parameter mechanism requires files; this is simpler than HTTP callbacks or message queues

**How It Connects**:
- **Input**: Model URL from user request (via Argo parameter injection)
- **Output**: Model file in MinIO + path written to `/tmp/minio_path.txt`
- **Next Step**: Format step reads the MinIO path from Argo parameter

**Error Handling**:
- HTTP errors (404, timeout): Script exits with code 1, Argo marks step as failed
- MinIO errors (auth failure, network): Same failure mechanism
- Argo can be configured to retry failed steps (not currently enabled)

---

### 4. Workflow Step 2: Format

**Location**: `workflow-steps/format/format.py`

**Purpose**: Converts models from their original format (PyTorch, Safetensors, HuggingFace) to llama.cpp's GGML format, which is optimized for CPU inference.

**What It Does**:

This step is the bridge between arbitrary model formats and the llama.cpp ecosystem. GGML is a tensor format designed for efficient loading and inference without GPU dependencies.

**Execution Logic**:
1. Receives via arguments:
   - `--input-path`: MinIO path from fetch step (e.g., `raw/tinyllama/model.bin`)
   - `--model-type`: Architecture identifier (llama, gpt2, falcon, etc.)

2. **Download Phase**:
   - Uses MinIO client to download from the `input-path`
   - Stores locally at `/tmp/input_model.bin`

3. **Conversion Phase** (production implementation):
   ```bash
   # This is what runs in a real deployment:
   python /llama.cpp/convert.py --model-type llama input.bin --outfile output.ggml.f16.bin --outtype f16
   ```
   - Reads model architecture (layers, dimensions, attention heads)
   - Extracts weights and converts to GGML tensor format
   - Writes as F16 (16-bit floating point) for balance between size and precision

4. **Upload Phase**:
   - Uploads converted model to MinIO at `formatted/{model_name}/{model}.ggml.f16.bin`
   - Writes output path to `/tmp/output_path.txt` for Argo

**Why F16 Format**:
- Reduces size by ~50% compared to F32 (original PyTorch models)
- Maintains reasonable precision for subsequent quantization
- Compatible with all quantization methods

**How It Connects**:
- **Input**: MinIO path from fetch step (passed via Argo parameter)
- **Output**: Formatted model in MinIO + path written to file
- **Next Step**: Quantize step receives the formatted model path

**Critical Aspect**: The conversion process is model-architecture-specific. The `--model-type` parameter determines which conversion script to use. For example, llama models have a different weight layout than GPT-2 models.

---

### 5. Workflow Step 3: Quantize

**Location**: `workflow-steps/quantize/quantize.py`

**Purpose**: Reduces model size through quantization—converting high-precision weights to lower-precision representations with minimal accuracy loss.

**What It Does**:

Quantization is the key to making LLMs practical for deployment. A 7B parameter model in F16 format is ~14GB; quantized to Q4_0, it becomes ~3.5GB while losing only ~1-2% accuracy.

**Execution Logic**:
1. Receives via arguments:
   - `--input-path`: Path to formatted model
   - `--quantization`: Type code (Q4_0, Q5_0, Q8_0, etc.)

2. **Download Phase**:
   - Downloads formatted model from MinIO

3. **Quantization Phase** (production implementation):
   ```bash
   # What actually runs:
   /llama.cpp/quantize input.ggml.f16.bin output.Q4_0.gguf Q4_0
   ```
   - Reads GGML model
   - Applies quantization algorithm:
     - **Q4_0**: 4-bit integers, symmetric quantization
     - **Q5_0**: 5-bit with better range
     - **Q8_0**: 8-bit for minimal loss
     - **K-quants** (Q2_K - Q6_K): K-means clustering for improved quality
   - Writes output as GGUF (successor to GGML with better metadata)

4. **Upload Phase**:
   - Uploads to MinIO at `quantized/{model_name}/{model}.{quant_type}.gguf`
   - Records file size (important metric for benchmark)
   - Writes path and metadata to `/tmp/output_path.txt`

**Quantization Trade-offs**:
```
Format    Size     Speed    Quality
Q2_K      25%      Fastest  Lowest
Q4_0      37.5%    Fast     Good
Q5_0      46.9%    Medium   Better
Q8_0      75%      Slower   Excellent
F16       100%     Slowest  Perfect
```

**How It Connects**:
- **Input**: Formatted model from format step
- **Output**: Quantized model in MinIO + metadata
- **Next Step**: Benchmark step tests the quantized model

**Why Multiple Quantizations**:
Users often want to compare trade-offs. The FastAPI service accepts `quant_types: ["q4_0", "q8_0"]` and submits separate workflows for each, enabling A/B testing.

---

### 6. Workflow Step 4: Benchmark

**Location**: `workflow-steps/benchmark/benchmark.py`

**Purpose**: Validates model performance through standardized tests and persists results for comparison and decision-making.

**What It Does**:

This is the quality gate before deployment. It answers: "Is this quantized model acceptable for production use?"

**Execution Logic**:
1. Receives via arguments:
   - `--model-path`: Path to quantized model in MinIO
   - `--quantization`: Type identifier
   - `--pg-host`, `--pg-user`, etc.: PostgreSQL connection details

2. **Download Phase**:
   - Downloads quantized model from MinIO

3. **Benchmark Phase** (production implementation):
   ```bash
   # Load model and run inference
   /llama.cpp/main -m model.gguf -n 128 --log-disable
   ```
   - **Load Time**: Measures seconds to load model into memory
   - **Inference Speed**: Tokens generated per second (higher is better)
   - **Memory Usage**: RSS memory during inference
   - **Perplexity**: Model quality metric (lower is better, measures prediction accuracy)

4. **Storage Phase**:
   - Connects to PostgreSQL
   - Creates `model_benchmarks` table if not exists
   - Inserts row with all metrics:
     ```sql
     INSERT INTO model_benchmarks (
       model_name, quantization_type, 
       model_size_mb, load_time_sec, 
       tokens_per_second, memory_usage_mb, 
       perplexity, timestamp
     ) VALUES (...)
     ```

5. **Completion**:
   - Writes status to `/tmp/status.txt`
   - Exits with code 0 (success) or 1 (failure)

**Why PostgreSQL**:
- **Historical Data**: Compare today's model against last week's
- **Multi-Model Comparison**: Which quantization method is best for this architecture?
- **Trend Analysis**: Is model quality improving over iterations?
- **Query Example**:
  ```sql
  SELECT model_name, quantization_type, 
         tokens_per_second, perplexity
  FROM model_benchmarks 
  WHERE model_name = 'gpt2'
  ORDER BY perplexity ASC;
  ```

**How It Connects**:
- **Input**: Quantized model from quantize step
- **Output**: Metrics in PostgreSQL database
- **End of Pipeline**: This is the final workflow step

**Decision Point**: After benchmarking, a human or automated system reviews PostgreSQL data to decide whether to deploy. If metrics are acceptable, they call the FastAPI `/deploy-model` endpoint.

---

### 7. ModelDeployment CRD: The Deployment Specification

**Location**: `manifests/crd/modeldeployment-crd.yaml`

**Purpose**: Defines a new Kubernetes resource type that represents "a deployed model serving endpoint."

**What It Does**:

Custom Resource Definitions (CRDs) extend Kubernetes with new object types. This CRD teaches Kubernetes about `ModelDeployment` resources.

**Specification Structure**:
```yaml
apiVersion: mlpipeline.example.com/v1
kind: ModelDeployment
metadata:
  name: model-tinyllama
spec:
  modelName: tinyllama              # Which model
  quantFile: quantized/.../model.gguf  # Path in MinIO
  replicas: 2                       # How many inference pods
  resources:
    cpu: "1000m"                    # Resource requirements
    memory: "2Gi"
```

**What This Represents**:
This is a declarative statement: "I want the tinyllama model, quantized as Q4_0, running with 2 replicas."

**Why Custom Resource**:
- **Declarative**: User states desired end state, not steps to get there
- **Kubernetes-Native**: Works with kubectl, stored in etcd, auditable
- **Operator Pattern**: Separates "what" (CRD) from "how" (operator)

**How It Connects**:
- **Created By**: FastAPI service's `/deploy-model` endpoint
- **Watched By**: Kopf operator
- **Results In**: Operator creating Deployment + Service resources

**Lifecycle**:
- User creates ModelDeployment → Operator creates resources
- User updates ModelDeployment (change replicas) → Operator updates Deployment
- User deletes ModelDeployment → Operator cleans up all created resources

---

### 8. Kopf Operator: The Deployment Controller

**Location**: `operator/operator.py`

**Purpose**: Watches for ModelDeployment resources and translates them into actual running infrastructure (Deployments, Services).

**What It Does**:

The operator is a control loop that continuously reconciles desired state (ModelDeployment specs) with actual state (running Pods).

**Execution Logic**:

The Kopf framework provides decorators that register handlers for Kubernetes events:

**On Create** (`@kopf.on.create`):
```python
def create_deployment(spec, name, namespace):
    # 1. Parse spec
    model_name = spec['modelName']  # e.g., "tinyllama"
    quant_file = spec['quantFile']  # e.g., "quantized/tinyllama/model.Q4_0.gguf"
    replicas = spec['replicas']     # e.g., 2
    
    # 2. Validate model exists in MinIO
    minio_client.stat_object(bucket, quant_file)  # Throws exception if missing
    
    # 3. Create Kubernetes Deployment
    deployment = V1Deployment(
        metadata=V1ObjectMeta(name=f"llama-serve-{model_name}"),
        spec=V1DeploymentSpec(
            replicas=replicas,
            selector=V1LabelSelector(matchLabels={"app": f"llama-serve-{model_name}"}),
            template=V1PodTemplateSpec(
                spec=V1PodSpec(
                    containers=[V1Container(
                        name="llama-serve",
                        image="localhost:5000/ml-pipeline-llama-serve:latest",
                        env=[
                            V1EnvVar(name="MODEL_NAME", value=model_name),
                            V1EnvVar(name="QUANT_FILE", value=quant_file),
                            V1EnvVar(name="MINIO_ENDPOINT", value="minio:9000"),
                            # ... MinIO credentials
                        ],
                        resources=V1ResourceRequirements(
                            requests={"cpu": spec['resources']['cpu'], 
                                     "memory": spec['resources']['memory']}
                        )
                    )]
                )
            )
        )
    )
    k8s_apps_api.create_namespaced_deployment(namespace, deployment)
    
    # 4. Create Kubernetes Service
    service = V1Service(
        metadata=V1ObjectMeta(name=f"llama-serve-{model_name}"),
        spec=V1ServiceSpec(
            selector={"app": f"llama-serve-{model_name}"},
            ports=[V1ServicePort(port=8000, targetPort=8000)]
        )
    )
    k8s_core_api.create_namespaced_service(namespace, service)
    
    # 5. Update ModelDeployment status
    return {
        'phase': 'Running',
        'endpoint': f'http://llama-serve-{model_name}:8000',
        'deploymentName': f'llama-serve-{model_name}'
    }
```

**On Update** (`@kopf.on.update`):
```python
def update_deployment(spec, old, new, name):
    # Check if replicas changed
    if spec['replicas'] != old['spec']['replicas']:
        # Patch existing Deployment
        deployment = k8s_api.read_namespaced_deployment(name)
        deployment.spec.replicas = spec['replicas']
        k8s_api.patch_namespaced_deployment(name, deployment)
```

**On Delete** (`@kopf.on.delete`):
```python
def delete_deployment(spec, name):
    # Clean up all resources created by this ModelDeployment
    k8s_apps_api.delete_namespaced_deployment(f"llama-serve-{model_name}")
    k8s_core_api.delete_namespaced_service(f"llama-serve-{model_name}")
```

**How It Connects**:
- **Input**: Watches ModelDeployment resources via Kubernetes API
- **Creates**: Deployment (manages Pods) and Service (load balances traffic)
- **Dependencies**: Requires RBAC permissions to create/update/delete resources
- **Runs As**: A Deployment in the cluster (itself managed by Kubernetes)

**Why Operator Pattern**:
- **Separation of Concerns**: Users declare intent, operator handles implementation
- **Automatic Reconciliation**: If someone manually deletes a Pod, operator recreates it
- **Extensibility**: Easy to add new resource types (e.g., HorizontalPodAutoscaler)

**Critical Aspect**: The operator is **level-triggered**, not **edge-triggered**. It doesn't just react to events; it continuously verifies actual state matches desired state. If the operator restarts, it re-examines all ModelDeployments and fixes any drift.

---

### 9. llama-serve: The Inference Runtime

**Location**: `llama-serve/serve.py`

**Purpose**: Loads quantized models into memory and serves inference requests via HTTP API.

**What It Does**:

This is the production serving component—the endpoint that receives user prompts and returns generated text.

**Startup Sequence**:
1. **Read Environment Variables**:
   - `MODEL_NAME`: Identifier
   - `QUANT_FILE`: Path in MinIO (e.g., `quantized/tinyllama/model.Q4_0.gguf`)
   - `MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`: Storage credentials

2. **Download Model**:
   ```python
   minio_client.fget_object(bucket, quant_file, "/tmp/model.gguf")
   ```

3. **Load Model into llama.cpp**:
   ```python
   # This is pseudocode; actual implementation uses llama-cpp-python bindings
   model = llama_cpp.Llama(
       model_path="/tmp/model.gguf",
       n_ctx=2048,        # Context window
       n_threads=4,       # CPU threads
       n_gpu_layers=0     # Use CPU only
   )
   ```

4. **Start HTTP Server**:
   - Exposes port 8000
   - Registers endpoints: `/v1/completions`, `/v1/chat/completions`

**Request Handling**:
```python
@app.post("/v1/completions")
def generate(request: CompletionRequest):
    # request.prompt = "Once upon a time"
    # request.max_tokens = 100
    
    output = model.generate(
        prompt=request.prompt,
        max_tokens=request.max_tokens,
        temperature=request.temperature,
        top_p=request.top_p
    )
    
    return {"text": output, "tokens": len(output.split())}
```

**How It Connects**:
- **Created By**: Operator when ModelDeployment is processed
- **Serves**: HTTP inference requests
- **Reads From**: MinIO (model file)
- **Accessed Via**: Kubernetes Service (load balances across replicas)

**Scaling Logic**:
- Kubernetes Deployment manages replicas
- Service distributes requests round-robin
- Each Pod loads the model independently (no shared state)
- Horizontal scaling: More replicas = more concurrent requests

**Resource Considerations**:
- **CPU**: Each inference thread uses ~1 core fully
- **Memory**: Model size + context window + overhead (e.g., 4GB model needs ~5GB pod)
- **Startup Time**: Model download + loading takes 10-30 seconds

---

### 10. MinIO: The Model Artifact Store

**Purpose**: S3-compatible object storage for all model files throughout their lifecycle.

**What It Does**:

MinIO provides persistent, versioned storage with S3 API compatibility. It's the system's source of truth for model files.

**Storage Layout**:
```
Bucket: models
├── raw/                          # Original downloaded models
│   ├── tinyllama/
│   │   └── model.bin             # 1.5 GB
│   └── gpt2/
│       └── model.safetensors
├── formatted/                    # GGML-converted models
│   ├── tinyllama/
│   │   └── tinyllama.ggml.f16.bin  # 750 MB (F16)
│   └── gpt2/
│       └── gpt2.ggml.f16.bin
└── quantized/                    # Production-ready models
    ├── tinyllama/
    │   ├── tinyllama.Q4_0.gguf   # 380 MB
    │   ├── tinyllama.Q5_0.gguf   # 470 MB
    │   └── tinyllama.Q8_0.gguf   # 750 MB
    └── gpt2/
        └── gpt2.Q4_0.gguf
```

**Why This Structure**:
- **Organized by Stage**: Easy to find models at each processing phase
- **Organized by Name**: Multiple models don't interfere
- **Multiple Quantizations**: Same base model, different optimizations

**Access Patterns**:
- **Write-Once**: Files are immutable after creation
- **Read-Many**: Benchmark and inference pods read the same files
- **Versioning**: MinIO can track object versions for rollback

**How It Connects**:
- **Written By**: Fetch, format, quantize steps
- **Read By**: Format, quantize, benchmark, llama-serve
- **Accessed Via**: MinIO Python SDK (`minio.Minio` client)

**Deployment Details**:
- **Pod**: Single `minio/minio` container
- **Service**: ClusterIP on port 9000
- **Credentials**: Environment variables (`MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD`)
- **Persistence**: In this setup, uses pod storage (not persistent); production would use PVC

---

### 11. PostgreSQL: The Metrics Database

**Purpose**: Persistent storage for benchmark results, enabling historical comparison and decision support.

**What It Does**:

PostgreSQL stores structured performance data that answers business questions like:
- Which quantization method gives the best speed/quality trade-off?
- Has model quality improved since last week?
- Which models are fast enough for real-time use?

**Schema**:
```sql
CREATE TABLE model_benchmarks (
    id SERIAL PRIMARY KEY,
    model_name VARCHAR(255),          -- e.g., "tinyllama"
    quantization_type VARCHAR(50),     -- e.g., "Q4_0"
    model_path TEXT,                   -- MinIO path
    model_size_mb FLOAT,               -- 380.5
    load_time_sec FLOAT,               -- 2.3
    tokens_per_second FLOAT,           -- 45.3
    memory_usage_mb FLOAT,             -- 480.0
    perplexity FLOAT,                  -- 5.67 (lower = better)
    status VARCHAR(50),                -- "success" or "failed"
    timestamp TIMESTAMP,               -- When benchmarked
    error TEXT                         -- Error message if failed
);
```

**Query Examples**:
```sql
-- Find fastest quantization for a model
SELECT quantization_type, tokens_per_second, perplexity
FROM model_benchmarks
WHERE model_name = 'tinyllama'
ORDER BY tokens_per_second DESC;

-- Compare quality across quantizations
SELECT quantization_type, 
       AVG(perplexity) as avg_perplexity,
       AVG(tokens_per_second) as avg_speed
FROM model_benchmarks
WHERE model_name = 'tinyllama'
GROUP BY quantization_type;

-- Track improvements over time
SELECT DATE(timestamp), AVG(perplexity)
FROM model_benchmarks
WHERE model_name = 'gpt2'
GROUP BY DATE(timestamp)
ORDER BY DATE(timestamp);
```

**How It Connects**:
- **Written By**: Benchmark workflow step
- **Read By**: Data analysts, dashboards, deployment decision systems
- **Accessed Via**: PostgreSQL protocol (psql, Python `psycopg2`, etc.)

**Deployment Details**:
- **ConfigMap**: Contains `init.sql` to create database and schema
- **PVC**: Persistent volume for data (survives pod restarts)
- **Service**: ClusterIP on port 5432

---

## End-to-End Flow: Complete Execution Trace

### Scenario: User Wants to Deploy TinyLlama Model

**Step 1: User Submits Processing Request**
```bash
curl -X POST http://localhost:9090/process-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_name": "tinyllama",
    "model_url": "https://huggingface.co/TinyLlama/model.bin",
    "quantization": "Q4_0"
  }'
```

**What Happens**:
1. FastAPI receives request
2. Validates JSON schema
3. Creates Workflow resource:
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
4. Submits to Kubernetes API
5. Returns response:
   ```json
   {
     "workflow_name": "model-pipeline-tinyllama-abc123",
     "status": "submitted",
     "track_url": "http://argo-server:2746/workflows/argo/model-pipeline-tinyllama-abc123"
   }
   ```

---

**Step 2: Argo Detects New Workflow**

Argo controller (runs as a Deployment in the cluster) watches for Workflow resources:
1. Detects new Workflow via Kubernetes watch API
2. Reads WorkflowTemplate `model-processing-pipeline`
3. Evaluates first step: `fetch-model`
4. Substitutes parameters:
   - `{{workflow.parameters.model-url}}` → actual URL
   - `{{workflow.parameters.model-name}}` → "tinyllama"

---

**Step 3: Fetch Pod Executes**

Argo creates Pod:
```yaml
apiVersion: v1
kind: Pod
metadata:
  name: model-pipeline-tinyllama-abc123-fetch-model-xyz
  namespace: argo
spec:
  containers:
  - name: main
    image: localhost:5000/ml-pipeline-fetch:latest
    command: [python, /app/fetch.py]
    args:
    - --model-url=https://huggingface.co/TinyLlama/model.bin
    - --model-name=tinyllama
    - --minio-endpoint=minio.default.svc.cluster.local:9000
    - --bucket=models
  restartPolicy: Never
```

**Inside the Pod**:
1. Script starts, parses arguments
2. Downloads model (1.5 GB) with progress tracking:
   ```
   Downloading from https://...
   Progress: 10.0%
   Progress: 20.0%
   ...
   Progress: 100.0%
   Download complete: /tmp/model.bin
   ```
3. Connects to MinIO
4. Uploads to `models/raw/tinyllama/model.bin`
5. Writes `/tmp/minio_path.txt`:
   ```
   raw/tinyllama/model.bin
   ```
6. Exits with code 0

Argo detects pod completion, reads `/tmp/minio_path.txt`, stores as output parameter.

---

**Step 4: Format Pod Executes**

Argo creates next pod with injected parameter:
```yaml
args:
- --model-name=tinyllama
- --input-path=raw/tinyllama/model.bin  # From fetch step output
- --model-type=llama
```

**Inside the Pod**:
1. Downloads `raw/tinyllama/model.bin` from MinIO → `/tmp/input_model.bin`
2. Runs conversion:
   ```bash
   python /llama.cpp/convert.py /tmp/input_model.bin \
     --outfile /tmp/tinyllama.ggml.f16.bin \
     --outtype f16
   ```
   Output:
   ```
   Loading model architecture...
   Converting 32 layers...
   Layer 1/32 complete
   Layer 2/32 complete
   ...
   Writing output file...
   Conversion complete: 750 MB
   ```
3. Uploads to MinIO: `formatted/tinyllama/tinyllama.ggml.f16.bin`
4. Writes `/tmp/output_path.txt`:
   ```
   formatted/tinyllama/tinyllama.ggml.f16.bin
   ```
5. Exits

---

**Step 5: Quantize Pod Executes**

Argo creates pod:
```yaml
args:
- --input-path=formatted/tinyllama/tinyllama.ggml.f16.bin  # From format step
- --quantization=Q4_0
```

**Inside the Pod**:
1. Downloads formatted model
2. Runs quantization:
   ```bash
   /llama.cpp/quantize /tmp/model.ggml.f16.bin \
     /tmp/tinyllama.Q4_0.gguf Q4_0
   ```
   Output:
   ```
   Loading GGML model...
   Model size: 750 MB
   Applying Q4_0 quantization...
   Output size: 380 MB (49% of original)
   Writing GGUF file...
   Quantization complete
   ```
3. Uploads to MinIO: `quantized/tinyllama/tinyllama.Q4_0.gguf`
4. Writes output path and metadata
5. Exits

---

**Step 6: Benchmark Pod Executes**

Argo creates final pod:
```yaml
args:
- --model-path=quantized/tinyllama/tinyllama.Q4_0.gguf
- --quantization=Q4_0
- --pg-host=postgres.default.svc.cluster.local
```

**Inside the Pod**:
1. Downloads quantized model
2. Runs benchmarks:
   ```bash
   /llama.cpp/main -m /tmp/model.gguf -n 128 --log-disable
   ```
   Measures:
   - Load time: 2.3 seconds
   - Inference: 45.3 tokens/second
   - Memory: 480 MB
   - Perplexity: 5.67
3. Connects to PostgreSQL:
   ```python
   conn = psycopg2.connect(
       host="postgres.default.svc.cluster.local",
       database="ml_pipeline",
       user="postgres"
   )
   cursor.execute("""
       INSERT INTO model_benchmarks 
       (model_name, quantization_type, tokens_per_second, perplexity, ...)
       VALUES ('tinyllama', 'Q4_0', 45.3, 5.67, ...)
   """)
   ```
4. Writes status: "success"
5. Exits

Argo marks workflow as **Succeeded**.

---

**Step 7: User Reviews Benchmarks**

Before deploying, user checks results:
```bash
kubectl exec -it postgres-pod -- psql -U postgres -d ml_pipeline -c \
  "SELECT quantization_type, tokens_per_second, perplexity 
   FROM model_benchmarks 
   WHERE model_name='tinyllama' 
   ORDER BY timestamp DESC LIMIT 5;"
```

Output:
```
 quantization_type | tokens_per_second | perplexity 
-------------------+-------------------+------------
 Q4_0              |              45.3 |       5.67
 Q5_0              |              38.1 |       5.42
 Q8_0              |              29.7 |       5.21
```

**Decision**: Q4_0 offers best speed, acceptable quality. Proceed with deployment.

---

**Step 8: User Submits Deployment Request**

```bash
curl -X POST http://localhost:9090/deploy-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_name": "tinyllama",
    "quant_file": "quantized/tinyllama/tinyllama.Q4_0.gguf",
    "replicas": 3,
    "resources_cpu": "1000m",
    "resources_memory": "2Gi"
  }'
```

**What Happens**:
1. FastAPI validates request
2. Verifies file exists in MinIO:
   ```python
   minio_client.stat_object("models", "quantized/tinyllama/tinyllama.Q4_0.gguf")
   ```
3. Creates ModelDeployment CRD:
   ```yaml
   apiVersion: mlpipeline.example.com/v1
   kind: ModelDeployment
   metadata:
     name: model-tinyllama
     namespace: default
   spec:
     modelName: tinyllama
     quantFile: quantized/tinyllama/tinyllama.Q4_0.gguf
     replicas: 3
     resources:
       cpu: "1000m"
       memory: "2Gi"
   ```
4. Returns:
   ```json
   {
     "deployment_name": "model-tinyllama",
     "status": "created",
     "namespace": "default"
   }
   ```

---

**Step 9: Operator Detects ModelDeployment**

Kopf operator (running as a pod) watches for ModelDeployment resources:
1. Detects new resource via Kubernetes watch
2. Triggers `@kopf.on.create` handler
3. Extracts spec: `modelName="tinyllama"`, `quantFile="..."`, `replicas=3`

---

**Step 10: Operator Creates Infrastructure**

**10a. Create Deployment**:
```python
deployment = V1Deployment(
    metadata=V1ObjectMeta(name="llama-serve-tinyllama"),
    spec=V1DeploymentSpec(
        replicas=3,
        selector=V1LabelSelector(matchLabels={"app": "llama-serve-tinyllama"}),
        template=V1PodTemplateSpec(
            metadata=V1ObjectMeta(labels={"app": "llama-serve-tinyllama"}),
            spec=V1PodSpec(
                containers=[V1Container(
                    name="llama-serve",
                    image="localhost:5000/ml-pipeline-llama-serve:latest",
                    env=[
                        V1EnvVar(name="MODEL_NAME", value="tinyllama"),
                        V1EnvVar(name="QUANT_FILE", value="quantized/tinyllama/tinyllama.Q4_0.gguf"),
                        V1EnvVar(name="MINIO_ENDPOINT", value="minio.default.svc.cluster.local:9000"),
                        V1EnvVar(name="MINIO_ACCESS_KEY", value="minioadmin"),
                        V1EnvVar(name="MINIO_SECRET_KEY", value="minioadmin"),
                        V1EnvVar(name="MINIO_BUCKET", value="models"),
                    ],
                    ports=[V1ContainerPort(containerPort=8000)],
                    resources=V1ResourceRequirements(
                        requests={"cpu": "1000m", "memory": "2Gi"},
                        limits={"cpu": "1000m", "memory": "2Gi"}
                    )
                )]
            )
        )
    )
)
k8s_api.create_namespaced_deployment("default", deployment)
```

Kubernetes scheduler places 3 pods across cluster nodes.

**10b. Create Service**:
```python
service = V1Service(
    metadata=V1ObjectMeta(name="llama-serve-tinyllama"),
    spec=V1ServiceSpec(
        selector={"app": "llama-serve-tinyllama"},
        ports=[V1ServicePort(port=8000, targetPort=8000)],
        type="ClusterIP"
    )
)
k8s_api.create_namespaced_service("default", service)
```

Service gets ClusterIP (e.g., `10.43.100.50`).

---

**Step 11: llama-serve Pods Start**

Each of the 3 pods:
1. Container starts, reads environment variables
2. Downloads model:
   ```python
   minio_client.fget_object(
       "models", 
       "quantized/tinyllama/tinyllama.Q4_0.gguf",
       "/tmp/model.gguf"
   )
   ```
3. Loads model into llama.cpp:
   ```python
   model = llama_cpp.Llama(
       model_path="/tmp/model.gguf",
       n_ctx=2048,
       n_threads=4
   )
   ```
4. Starts FastAPI server on port 8000
5. Logs: "Model loaded successfully. Serving on 0.0.0.0:8000"

Kubernetes marks pods as **Ready** after health check passes.

---

**Step 12: User Sends Inference Request**

User port-forwards to service:
```bash
kubectl port-forward svc/llama-serve-tinyllama 8000:8000
```

Then queries:
```bash
curl -X POST http://localhost:8000/v1/completions \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "Once upon a time in a galaxy far away",
    "max_tokens": 100,
    "temperature": 0.7
  }'
```

**Request Flow**:
1. Traffic hits Service `llama-serve-tinyllama:8000`
2. Service load-balances to one of 3 pods (round-robin)
3. Selected pod's llama-serve process:
   ```python
   @app.post("/v1/completions")
   def generate(request: CompletionRequest):
       output = model.generate(
           prompt=request.prompt,
           max_tokens=request.max_tokens,
           temperature=request.temperature
       )
       return {"text": output}
   ```
4. llama.cpp generates tokens:
   ```
   Prompt: "Once upon a time in a galaxy far away"
   Generated: "there lived a brave Jedi knight named Luke Skywalker..."
   ```
5. Returns JSON response:
   ```json
   {
     "text": "there lived a brave Jedi knight named Luke Skywalker who fought against the evil Empire and saved the galaxy from destruction",
     "tokens": 23,
     "finish_reason": "stop"
   }
   ```

---

## Data Flow Diagram

```
User Request
    |
    v
[FastAPI Service]
    |
    +---> Creates Workflow ----> [Argo Workflows]
    |                                |
    |                                v
    |                        [Fetch Pod] --download--> External URL
    |                                |
    |                                +--upload--> [MinIO: raw/]
    |                                |
    |                                v
    |                        [Format Pod] <--download-- [MinIO: raw/]
    |                                |
    |                                +--upload--> [MinIO: formatted/]
    |                                |
    |                                v
    |                        [Quantize Pod] <--download-- [MinIO: formatted/]
    |                                |
    |                                +--upload--> [MinIO: quantized/]
    |                                |
    |                                v
    |                        [Benchmark Pod] <--download-- [MinIO: quantized/]
    |                                |
    |                                +--insert--> [PostgreSQL]
    |
    +---> Creates ModelDeployment ---> [Kopf Operator]
                                            |
                                            v
                                    [Deployment + Service]
                                            |
                                            v
                                    [llama-serve Pods] <--download-- [MinIO: quantized/]
                                            |
                                            v
                                    Serves HTTP /v1/completions
                                            |
                                            v
                                    Returns Generated Text
```

---

## Design Principles and Architectural Decisions

### 1. Immutable Infrastructure
- Models in MinIO are never modified after upload
- Each processing stage writes to a new path
- Enables rollback, A/B testing, and audit trails

### 2. Eventual Consistency
- Kubernetes resources are eventually consistent
- Operator continuously reconciles state
- No reliance on synchronous callbacks

### 3. Loose Coupling
- Components communicate via MinIO (storage) and K8s API (control plane)
- No direct HTTP calls between services
- Easy to replace individual components

### 4. Declarative Configuration
- Users specify "what" (I want model X deployed with Y replicas)
- System determines "how" (operator creates resources)
- Kubernetes reconciliation handles failures

### 5. Observable by Default
- All state stored in Kubernetes resources (queryable via kubectl)
- PostgreSQL provides historical metrics
- Workflow status visible in Argo UI

### 6. Fail-Fast Validation
- FastAPI validates inputs before creating resources
- Operator verifies model existence before deployment
- Benchmark step fails loudly if metrics are poor

### 7. Resource Isolation
- Each workflow step runs in isolated container
- Failed quantization doesn't affect fetch
- Pods have CPU/memory limits to prevent resource exhaustion

---

## Extension Points

### Adding New Workflow Steps
To add a new step (e.g., "fine-tune"):
1. Create `workflow-steps/finetune/finetune.py`
2. Build Docker image: `ml-pipeline-finetune`
3. Add step to `workflow-template.yaml`:
   ```yaml
   - name: finetune
     inputs:
       parameters:
         - name: input-path
           value: "{{steps.format.outputs.parameters.output-path}}"
     container:
       image: localhost:5000/ml-pipeline-finetune:latest
   ```
4. Insert into step sequence between format and quantize

### Supporting New Model Types
To support GPT-2:
1. Update format step to detect model type:
   ```python
   if model_type == "gpt2":
       run_command(["python", "/llama.cpp/convert-gpt2.py", ...])
   elif model_type == "llama":
       run_command(["python", "/llama.cpp/convert-llama.py", ...])
   ```
2. Pass `model_type` parameter through workflow

### Adding Auto-Scaling
To auto-scale llama-serve based on load:
1. Operator creates HorizontalPodAutoscaler:
   ```python
   hpa = V1HorizontalPodAutoscaler(
       spec=V1HorizontalPodAutoscalerSpec(
           scaleTargetRef=...,
           minReplicas=spec.get('minReplicas', 1),
           maxReplicas=spec.get('maxReplicas', 10),
           targetCPUUtilizationPercentage=80
       )
   )
   ```
2. Update ModelDeployment CRD schema to include `minReplicas`/`maxReplicas`

### Integrating with CI/CD
To trigger processing on model commits:
1. GitHub webhook → FastAPI `/process-model` endpoint
2. Workflow runs automatically
3. If benchmarks pass threshold, auto-deploy via `/deploy-model`
4. Slack notification with PostgreSQL metrics

---

## Troubleshooting Flows

### Workflow Fails at Quantize Step
1. Check workflow status:
   ```bash
   kubectl get workflow -n argo model-pipeline-xyz
   ```
2. View step logs:
   ```bash
   kubectl logs -n argo model-pipeline-xyz-quantize-abc
   ```
3. Common causes:
   - Input file corrupted → Check format step logs
   - Out of memory → Increase Pod memory limit in WorkflowTemplate
   - Wrong quantization type → Check valid types in quantize.py

### Model Deployment Not Starting
1. Check ModelDeployment status:
   ```bash
   kubectl get modeldeployment model-tinyllama -o yaml
   ```
2. Check operator logs:
   ```bash
   kubectl logs -l app=ml-pipeline-operator
   ```
3. Common causes:
   - Model file doesn't exist in MinIO → Verify path
   - RBAC permission denied → Check operator ClusterRole
   - Operator crashed → Check for Python exceptions in logs

### Inference Requests Timing Out
1. Check pod status:
   ```bash
   kubectl get pods -l app=llama-serve-tinyllama
   ```
2. Check pod logs:
   ```bash
   kubectl logs llama-serve-tinyllama-xyz
   ```
3. Common causes:
   - Model not loaded (startup failed) → Check MinIO credentials
   - Out of memory (OOMKilled) → Increase memory limit
   - Pod not ready → Check readiness probe configuration

---

## Performance Characteristics

### Workflow Execution Time (TinyLlama 1.1B)
- Fetch: 2-5 minutes (depends on download speed)
- Format: 3-5 minutes (CPU-bound conversion)
- Quantize: 1-2 minutes (CPU-bound)
- Benchmark: 2-3 minutes (inference testing)
- **Total**: ~10-15 minutes

### Scaling Limits
- **Workflows**: Argo can handle 100+ concurrent workflows
- **Deployments**: Operator can manage 100+ ModelDeployments
- **Inference**: Limited by cluster resources (CPU/memory)

### Resource Requirements (per 7B model Q4_0)
- **Workflow Pod**: 2 CPU, 4 GB memory
- **Inference Pod**: 4 CPU, 6 GB memory
- **Throughput**: ~20-30 tokens/second per pod

---

## Security Considerations

### Secrets Management
- MinIO credentials stored as environment variables
- Production should use Kubernetes Secrets or external secret management (Vault)

### Network Isolation
- All services use ClusterIP (internal only)
- External access requires port-forward or Ingress with authentication

### RBAC Boundaries
- FastAPI ServiceAccount: Can create Workflows and ModelDeployments
- Operator ServiceAccount: Can create Deployments and Services
- Workflow ServiceAccount: Can read from MinIO (no write to critical namespaces)

### Model Validation
- Benchmark step validates model quality before deployment
- Operator verifies file existence before creating infrastructure
- Failed benchmarks prevent bad models from reaching production

---

## Summary

This system implements a production-grade ML pipeline with:

**Input**: Model URL + quantization preferences
**Output**: Benchmarked, optimized model deployed as scalable inference service

**Key Characteristics**:
- **Automated**: No manual steps between submission and deployment
- **Observable**: All state in Kubernetes + PostgreSQL
- **Scalable**: Horizontal scaling at workflow and inference layers
- **Reliable**: Kubernetes self-healing, immutable artifacts
- **Extensible**: Add steps, model types, or deployment strategies easily

**Primary Use Case**: Organizations that need to process multiple LLMs, test different quantizations, and deploy the best-performing variants with minimal operational overhead.

The architecture separates concerns (API, orchestration, processing, deployment) while using Kubernetes as the integration layer, enabling each component to evolve independently while maintaining system coherence.
