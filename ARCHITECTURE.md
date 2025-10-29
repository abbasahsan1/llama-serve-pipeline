# System Architecture Diagram

## High-Level Overview

```
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃                         EXTERNAL ACCESS                          ┃
┃                                                                   ┃
┃                    ┌─────────────────────┐                       ┃
┃                    │   Istio Gateway     │                       ┃
┃                    │  (Port 80/443)      │                       ┃
┃                    └──────────┬──────────┘                       ┃
┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┃━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛
                                ┃
                                ┃ VirtualService Routes
                                ┃
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┻━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃                      API GATEWAY LAYER                           ┃
┃                                                                   ┃
┃   ┌──────────────────────────────────────────────────────┐      ┃
┃   │           FastAPI Control Plane                      │      ┃
┃   │                                                       │      ┃
┃   │  Endpoints:                                          │      ┃
┃   │  • POST /process-model   → Trigger Workflow         │      ┃
┃   │  • POST /deploy-model    → Create CRD               │      ┃
┃   │  • GET  /deployments     → List Deployments         │      ┃
┃   │  • GET  /workflow/status → Check Progress           │      ┃
┃   │                                                       │      ┃
┃   │  Service: fastapi-service.default.svc:8080          │      ┃
┃   └───────────────┬──────────────────┬───────────────────┘      ┃
┗━━━━━━━━━━━━━━━━━━┃━━━━━━━━━━━━━━━━━━┃━━━━━━━━━━━━━━━━━━━━━━━━━┛
                    ┃                  ┃
                    ┃                  ┃
        ┌───────────┘                  └──────────────┐
        │                                             │
        ▼                                             ▼
┏━━━━━━━━━━━━━━━━━━━━━━━┓               ┏━━━━━━━━━━━━━━━━━━━━━━━┓
┃  WORKFLOW PROCESSING  ┃               ┃   DEPLOYMENT CONTROL  ┃
┃                       ┃               ┃                       ┃
┃  ┌─────────────────┐  ┃               ┃  ┌─────────────────┐  ┃
┃  │  Argo Workflow  │  ┃               ┃  │  Kopf Operator  │  ┃
┃  │     Engine      │  ┃               ┃  │   (Watches CRD) │  ┃
┃  └────────┬────────┘  ┃               ┃  └────────┬────────┘  ┃
┃           │           ┃               ┃           │           ┃
┃           │           ┃               ┃           │           ┃
┃  ┌────────▼────────┐  ┃               ┃  ┌────────▼────────┐  ┃
┃  │  WorkflowTemplate│  ┃               ┃  │ ModelDeployment │  ┃
┃  │  model-processing│  ┃               ┃  │      CRD        │  ┃
┃  └────────┬────────┘  ┃               ┃  └────────┬────────┘  ┃
┃           │           ┃               ┃           │           ┃
┃  ┌────────▼─────────┐ ┃               ┃           │           ┃
┃  │  Pipeline Steps  │ ┃               ┃  Creates  │           ┃
┃  │                  │ ┃               ┃           ▼           ┃
┃  │  1. Fetch        │ ┃               ┃  ┌─────────────────┐  ┃
┃  │     ↓            │ ┃               ┃  │  K8s Deployment │  ┃
┃  │  2. Format       │ ┃               ┃  │  + Service      │  ┃
┃  │     ↓            │ ┃               ┃  │                 │  ┃
┃  │  3. Quantize     │ ┃               ┃  │  llama-serve    │  ┃
┃  │     ↓            │ ┃               ┃  │  containers     │  ┃
┃  │  4. Benchmark    │ ┃               ┃  └─────────────────┘  ┃
┃  └──────────────────┘ ┃               ┃                       ┃
┃  Namespace: argo      ┃               ┃  Namespace: default   ┃
┗━━━━━━━━━━┃━━━━━━━━━━━┛               ┗━━━━━━━━━━┃━━━━━━━━━━━┛
           │                                       │
           │                                       │
           └───────────┬───────────────────────────┘
                       │
                       ▼
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃                        STORAGE LAYER                             ┃
┃                                                                   ┃
┃  ┌──────────────────────────────┐    ┌──────────────────────┐   ┃
┃  │          MinIO               │    │     PostgreSQL       │   ┃
┃  │   (Object Storage)           │    │  (Metadata Store)    │   ┃
┃  │                              │    │                      │   ┃
┃  │  Buckets:                    │    │  Tables:             │   ┃
┃  │  • models/                   │    │  • model_benchmarks  │   ┃
┃  │    - raw/                    │    │  • model_deployments │   ┃
┃  │    - formatted/              │    │                      │   ┃
┃  │    - quantized/              │    │  Port: 5432          │   ┃
┃  │  • artifacts/                │    │                      │   ┃
┃  │                              │    │  Database:           │   ┃
┃  │  Service: my-minio.minio:9000│    │  ml_pipeline         │   ┃
┃  └──────────────────────────────┘    └──────────────────────┘   ┃
┃                                                                   ┃
┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛
```

---

## Detailed Workflow Processing Pipeline

```
USER REQUEST: Process Model
           │
           ▼
    ┌─────────────┐
    │  FastAPI    │  Creates Workflow from template
    │  /process-  │  with parameters (model_url, quantization, etc.)
    │  model      │
    └──────┬──────┘
           │
           ▼
    ┌──────────────────────────────────────────────────────┐
    │         Argo Workflow: model-pipeline-{name}         │
    │                                                       │
    │  ┌─────────────────────────────────────────────┐    │
    │  │              STEP 1: FETCH                  │    │
    │  │  ┌───────────────────────────────────────┐  │    │
    │  │  │ Container: ml-pipeline-fetch          │  │    │
    │  │  │                                       │  │    │
    │  │  │ 1. Download model from URL            │  │    │
    │  │  │ 2. Upload to MinIO                    │  │    │
    │  │  │    → models/raw/{model_name}/         │  │    │
    │  │  │ 3. Output: minio_path, filename       │  │    │
    │  │  └───────────────────────────────────────┘  │    │
    │  └─────────────────┬───────────────────────────┘    │
    │                    │                                 │
    │  ┌─────────────────▼───────────────────────────┐    │
    │  │              STEP 2: FORMAT                 │    │
    │  │  ┌───────────────────────────────────────┐  │    │
    │  │  │ Container: ml-pipeline-format         │  │    │
    │  │  │                                       │  │    │
    │  │  │ 1. Download from MinIO (raw/)         │  │    │
    │  │  │ 2. Convert to llama.cpp format        │  │    │
    │  │  │ 3. Upload to MinIO                    │  │    │
    │  │  │    → models/formatted/{model_name}/   │  │    │
    │  │  │ 4. Output: output_path                │  │    │
    │  │  └───────────────────────────────────────┘  │    │
    │  └─────────────────┬───────────────────────────┘    │
    │                    │                                 │
    │  ┌─────────────────▼───────────────────────────┐    │
    │  │            STEP 3: QUANTIZE                 │    │
    │  │  ┌───────────────────────────────────────┐  │    │
    │  │  │ Container: ml-pipeline-quantize       │  │    │
    │  │  │                                       │  │    │
    │  │  │ 1. Download from MinIO (formatted/)   │  │    │
    │  │  │ 2. Run quantization (Q4_1, Q5_0, etc) │  │    │
    │  │  │ 3. Generate GGUF file                 │  │    │
    │  │  │ 4. Upload to MinIO                    │  │    │
    │  │  │    → models/quantized/{model_name}/   │  │    │
    │  │  │ 5. Output: output_path, filename      │  │    │
    │  │  └───────────────────────────────────────┘  │    │
    │  └─────────────────┬───────────────────────────┘    │
    │                    │                                 │
    │  ┌─────────────────▼───────────────────────────┐    │
    │  │            STEP 4: BENCHMARK                │    │
    │  │  ┌───────────────────────────────────────┐  │    │
    │  │  │ Container: ml-pipeline-benchmark      │  │    │
    │  │  │                                       │  │    │
    │  │  │ 1. Download from MinIO (quantized/)   │  │    │
    │  │  │ 2. Run performance tests              │  │    │
    │  │  │    - Load time                        │  │    │
    │  │  │    - Tokens per second                │  │    │
    │  │  │    - Memory usage                     │  │    │
    │  │  │    - Perplexity                       │  │    │
    │  │  │ 3. Store results in PostgreSQL        │  │    │
    │  │  │    → model_benchmarks table           │  │    │
    │  │  │ 4. Output: status, metrics            │  │    │
    │  │  └───────────────────────────────────────┘  │    │
    │  └───────────────────────────────────────────────┘    │
    │                                                       │
    └───────────────────────────────────────────────────────┘
                           │
                           ▼
                    WORKFLOW COMPLETE
              Model ready for deployment in MinIO
```

---

## Detailed Deployment Flow

```
USER REQUEST: Deploy Model
           │
           ▼
    ┌─────────────┐
    │  FastAPI    │  Creates ModelDeployment CRD
    │  /deploy-   │  with spec: model_name, quant_file, replicas
    │  model      │
    └──────┬──────┘
           │
           ▼
    ┌──────────────────────────────────────────────────────┐
    │      Kubernetes: ModelDeployment CRD Created         │
    │                                                       │
    │  apiVersion: mlpipeline.example.com/v1               │
    │  kind: ModelDeployment                               │
    │  metadata:                                           │
    │    name: model-{model_name}                          │
    │  spec:                                               │
    │    modelName: {model_name}                           │
    │    quantFile: quantized/.../model.gguf               │
    │    replicas: 1                                       │
    └─────────────────────┬────────────────────────────────┘
                          │
                          │ WATCH EVENT
                          ▼
    ┌──────────────────────────────────────────────────────┐
    │          Kopf Operator Detects CRD                   │
    │                                                       │
    │  @kopf.on.create handler triggered                   │
    │                                                       │
    │  Actions:                                            │
    │  1. Verify model exists in MinIO                     │
    │     ✓ Check: minio.stat_object(quantFile)            │
    │                                                       │
    │  2. Create Kubernetes Deployment                     │
    │     ┌────────────────────────────────────┐           │
    │     │  Name: llama-serve-{model_name}    │           │
    │     │  Image: ml-pipeline-llama-serve    │           │
    │     │  Replicas: 1                       │           │
    │     │  Env:                              │           │
    │     │    MODEL_NAME={model_name}         │           │
    │     │    QUANT_FILE={quant_file}         │           │
    │     │    MINIO_ENDPOINT=...              │           │
    │     └────────────────────────────────────┘           │
    │                                                       │
    │  3. Create Kubernetes Service                        │
    │     ┌────────────────────────────────────┐           │
    │     │  Name: llama-serve-{model_name}    │           │
    │     │  Port: 8000                        │           │
    │     │  Selector: app=llama-serve-{...}   │           │
    │     └────────────────────────────────────┘           │
    │                                                       │
    │  4. Update CRD Status                                │
    │     status:                                          │
    │       phase: Running                                 │
    │       endpoint: http://llama-serve-{...}:8000        │
    │       deploymentName: llama-serve-{...}              │
    └───────────────────────┬──────────────────────────────┘
                            │
                            ▼
    ┌──────────────────────────────────────────────────────┐
    │         Pod: llama-serve-{model_name}-xxxxx          │
    │                                                       │
    │  Container Startup:                                  │
    │  1. Initialize MinIO client                          │
    │  2. Download model from MinIO                        │
    │     models/quantized/{model_name}/{file}.gguf        │
    │     → /tmp/{file}.gguf                               │
    │  3. Load model into memory                           │
    │  4. Start FastAPI server on port 8000                │
    │  5. Ready to serve inference requests                │
    │                                                       │
    │  Endpoints Available:                                │
    │  • GET  /              → Health check                │
    │  • GET  /health        → K8s probe                   │
    │  • POST /inference     → Run inference               │
    │  • POST /v1/completions → OpenAI-compatible          │
    │  • GET  /model-info    → Model metadata              │
    └───────────────────────┬──────────────────────────────┘
                            │
                            ▼
    ┌──────────────────────────────────────────────────────┐
    │     Service: llama-serve-{model_name}.default:8000   │
    │                                                       │
    │  ClusterIP service exposing pod(s)                   │
    │  Accessible within cluster                           │
    │                                                       │
    │  Optional: Istio VirtualService for external access  │
    └──────────────────────────────────────────────────────┘
                            │
                            ▼
                     MODEL IS LIVE!
              Ready to accept inference requests
```

---

## Data Flow Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                     DATA FLOW PATHS                         │
└─────────────────────────────────────────────────────────────┘

PATH 1: Model Artifacts
━━━━━━━━━━━━━━━━━━━━━━
External URL 
    → Fetch Step 
    → MinIO (raw/)
    → Format Step 
    → MinIO (formatted/)
    → Quantize Step 
    → MinIO (quantized/)
    → Operator 
    → llama-serve Pod
    → Model Loaded & Ready

PATH 2: Benchmark Metadata
━━━━━━━━━━━━━━━━━━━━━━━━━
Benchmark Step 
    → PostgreSQL (model_benchmarks table)
    → Available for queries via FastAPI or SQL

PATH 3: Deployment Tracking
━━━━━━━━━━━━━━━━━━━━━━━━━━
FastAPI 
    → ModelDeployment CRD
    → Operator 
    → Updates CRD Status
    → Queryable via FastAPI /deployments

PATH 4: User Requests
━━━━━━━━━━━━━━━━━━━
External User 
    → Istio Gateway 
    → VirtualService 
    → FastAPI Service
    → Argo/K8s APIs
    → Resources Created

PATH 5: Inference Requests
━━━━━━━━━━━━━━━━━━━━━━━━
User 
    → Istio Gateway (optional)
    → llama-serve Service
    → llama-serve Pod
    → Model Inference
    → Response
```

---

## Network Topology

```
┌──────────────────────────────────────────────────────────┐
│                     NAMESPACES                           │
└──────────────────────────────────────────────────────────┘

┏━━━━━━━━━━━━━━━━━━┓  ┏━━━━━━━━━━━━━━━━━━┓  ┏━━━━━━━━━━━━━━━━━━┓
┃  istio-system    ┃  ┃      argo        ┃  ┃      minio       ┃
┃                  ┃  ┃                  ┃  ┃                  ┃
┃ • Gateway        ┃  ┃ • argo-server    ┃  ┃ • my-minio       ┃
┃ • IngressGW      ┃  ┃ • Workflows      ┃  ┃ • Buckets        ┃
┃ • istiod         ┃  ┃ • Templates      ┃  ┃                  ┃
┗━━━━━━━━━━━━━━━━━━┛  ┗━━━━━━━━━━━━━━━━━━┛  ┗━━━━━━━━━━━━━━━━━━┛

┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃                        default                               ┃
┃                                                               ┃
┃  • fastapi-service             (Control Plane)               ┃
┃  • ml-pipeline-operator        (CRD Controller)              ┃
┃  • postgres                    (Database)                    ┃
┃  • llama-serve-model-1         (Model Runtime)               ┃
┃  • llama-serve-model-2         (Model Runtime)               ┃
┃  • ...                                                        ┃
┃                                                               ┃
┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛

Service Communication:
─────────────────────
• fastapi-service.default.svc.cluster.local:8080
• argo-server.argo.svc.cluster.local:2746
• my-minio.minio.svc.cluster.local:9000
• postgres.default.svc.cluster.local:5432
• llama-serve-{model}.default.svc.cluster.local:8000
```

---

## Component Interaction Matrix

```
┌─────────────┬─────┬─────┬───────┬─────────┬──────┬──────────┐
│ Component   │ Argo│MinIO│Postgres│K8s API │Istio │ llama    │
├─────────────┼─────┼─────┼───────┼─────────┼──────┼──────────┤
│ FastAPI     │  ✓  │     │        │    ✓    │  ✓   │          │
│ Argo        │     │  ✓  │   ✓    │    ✓    │      │          │
│ Operator    │     │  ✓  │        │    ✓    │      │    ✓     │
│ llama-serve │     │  ✓  │        │         │      │          │
│ Fetch       │     │  ✓  │        │         │      │          │
│ Format      │     │  ✓  │        │         │      │          │
│ Quantize    │     │  ✓  │        │         │      │          │
│ Benchmark   │     │  ✓  │   ✓    │         │      │          │
└─────────────┴─────┴─────┴───────┴─────────┴──────┴──────────┘

✓ = Direct interaction/dependency
```

---

This architecture provides:
✅ Separation of concerns
✅ Scalability (horizontal scaling of models)
✅ Fault tolerance (pod restarts, health checks)
✅ Observability (logs, status endpoints)
✅ Security (RBAC, service mesh)
✅ Flexibility (modular components)
