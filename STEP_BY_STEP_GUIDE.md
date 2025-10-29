# ML Pipeline - Complete Step-by-Step Guide

This guide walks you through setting up and using the complete ML model processing and serving pipeline.

## Prerequisites

- Docker installed and running
- kubectl installed
- k3d installed
- Helm installed (for Istio and MinIO)
- At least 8GB RAM available
- curl and jq installed (for testing)

## Architecture Quick Reference

```
┌─────────────────────────────────────────────────────────────┐
│                     Istio Gateway (External)                 │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ▼
              ┌──────────────────────┐
              │  FastAPI Control     │
              │  Plane (Gateway)     │
              └────┬─────────────┬───┘
                   │             │
        ┌──────────▼─────┐  ┌───▼──────────┐
        │ Argo Workflows │  │ Operator     │
        │ (Processing)   │  │ (Deployment) │
        └───┬────────────┘  └──┬───────────┘
            │                  │
  ┌─────────┼──────────────────┼────────────┐
  │         │                  │            │
  ▼         ▼                  ▼            ▼
┌────┐  ┌───────┐         ┌────────┐   ┌──────┐
│Fetch│→│Format │→┌──────►│llama-  │   │Postgres│
└────┘  └───┬───┘ │       │serve   │   └────────┘
             │     │       └────────┘
             ▼     │
        ┌─────────┐│
        │Quantize ││
        └────┬────┘│
             │     │
             ▼     │
        ┌─────────┐│
        │Benchmark││
        └─────────┘│
             │     │
             ▼     ▼
          ┌──────────┐
          │  MinIO   │
          │ (Storage)│
          └──────────┘
```

## Step 1: Initial Setup

### 1.1 Create k3d Cluster with Local Registry

```bash
make cluster-setup
```

This command:
- Creates a local Docker registry on port 5000
- Creates a k3d cluster named `ml-cluster`
- Configures the cluster to use the local registry

Verify:
```bash
make cluster_setup_info
```

### 1.2 Install Core Infrastructure

Install all required infrastructure components:

```bash
# Install everything at once
make install_all
```

Or install individually:
```bash
make install_istio    # Service mesh
make install_argo     # Workflow engine
make install_minio    # Object storage
make install_postgres # Database
make setup_minio_buckets  # Initialize MinIO
```

This takes 5-10 minutes. Coffee time! ☕

**What gets installed:**
- **Istio**: Service mesh for traffic management
- **Argo Workflows**: Pipeline orchestration
- **MinIO**: Object storage for models
- **PostgreSQL**: Metadata and benchmark storage

## Step 2: Build Container Images

Build all container images and push to local registry:

```bash
make build_all
```

This builds:
- `ml-pipeline-fetch`: Downloads models
- `ml-pipeline-format`: Converts model formats
- `ml-pipeline-quantize`: Quantizes models
- `ml-pipeline-benchmark`: Performance testing
- `ml-pipeline-fastapi`: API gateway
- `ml-pipeline-operator`: Custom controller
- `ml-pipeline-llama-serve`: Model serving runtime

Verify images:
```bash
make list_images
```

## Step 3: Deploy Application Components

Deploy all application components:

```bash
make deploy_all
```

Or deploy individually:
```bash
make deploy_crd            # ModelDeployment CRD
make register_workflow     # Argo workflow template
make deploy_operator       # Kopf operator
make deploy_fastapi        # API gateway
make deploy_istio_gateway  # Istio routing
```

**What gets deployed:**
- ModelDeployment Custom Resource Definition
- Kopf operator (watches for ModelDeployment CRDs)
- FastAPI control plane (REST API)
- Argo workflow template (processing pipeline)
- Istio gateway and virtual services

Check status:
```bash
make status
```

## Step 4: Access the API

In one terminal, port-forward the FastAPI service:

```bash
make port_forward_fastapi
```

The API is now available at: `http://localhost:8080`

Test the health endpoint:
```bash
curl http://localhost:8080/
```

## Step 5: Process Your First Model

### 5.1 Submit a Model for Processing

```bash
curl -X POST http://localhost:8080/process-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_url": "https://example.com/path/to/model.bin",
    "model_name": "llama-7b",
    "quantization": "Q4_1",
    "model_type": "llama"
  }'
```

Response:
```json
{
  "message": "Model processing workflow submitted",
  "workflow_name": "model-pipeline-llama-7b-xxxxx",
  "namespace": "argo",
  "status": "submitted",
  "track_url": "http://argo-server.argo.svc.cluster.local:2746/workflows/argo/model-pipeline-llama-7b-xxxxx"
}
```

### 5.2 Track Workflow Progress

Check workflow status:
```bash
curl http://localhost:8080/workflow/model-pipeline-llama-7b-xxxxx/status
```

Or use Argo UI:
```bash
# In a separate terminal
make argo_ui
# Then visit: http://localhost:2746
```

### 5.3 What Happens in the Workflow?

1. **Fetch Step**: Downloads model from URL → uploads to MinIO (`models/raw/`)
2. **Format Step**: Converts to llama.cpp format → saves to MinIO (`models/formatted/`)
3. **Quantize Step**: Quantizes model to GGUF → saves to MinIO (`models/quantized/`)
4. **Benchmark Step**: Runs performance tests → stores results in PostgreSQL

All artifacts are stored in MinIO for later use.

## Step 6: Deploy a Model for Serving

Once the workflow completes, deploy the quantized model:

```bash
curl -X POST http://localhost:8080/deploy-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_name": "llama-7b",
    "quant_file": "quantized/llama-7b/llama-7b.Q4_1.gguf",
    "replicas": 1,
    "resources_cpu": "1000m",
    "resources_memory": "2Gi"
  }'
```

### 6.1 What Happens During Deployment?

1. FastAPI creates a `ModelDeployment` CRD
2. Kopf operator watches and detects the new CRD
3. Operator verifies model exists in MinIO
4. Operator creates:
   - Deployment running `llama-serve` container
   - Service exposing the deployment
5. `llama-serve` downloads model from MinIO and loads it
6. Model is ready for inference!

### 6.2 Check Deployment Status

List all deployments:
```bash
curl http://localhost:8080/deployments
```

Or check via kubectl:
```bash
kubectl get modeldeployments
kubectl get pods | grep llama-serve
kubectl get svc | grep llama-serve
```

## Step 7: Run Inference

Once deployed, you can call the model serving endpoint:

```bash
# Port-forward to the specific model service
kubectl port-forward svc/llama-serve-llama-7b 8000:8000

# In another terminal, run inference
curl -X POST http://localhost:8000/inference \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "Once upon a time",
    "max_tokens": 128,
    "temperature": 0.7
  }'
```

## Step 8: Monitor and Manage

### 8.1 View Logs

```bash
# Operator logs
make logs_operator

# FastAPI service logs
make logs_fastapi

# Specific workflow logs
kubectl logs -n argo <workflow-pod-name>

# Model serving logs
kubectl logs <llama-serve-pod-name>
```

### 8.2 Access UIs

```bash
# Argo Workflows UI
make argo_ui

# MinIO Console
make minio_ui

# Check all statuses
make status
```

### 8.3 Delete a Deployment

```bash
curl -X DELETE http://localhost:8080/deployments/model-llama-7b
```

## Step 9: Run Automated Tests

```bash
# Make sure FastAPI is port-forwarded first
make port_forward_fastapi

# In another terminal
make test
```

## Common Operations

### Restart Components

```bash
make restart_operator   # Restart operator
make restart_fastapi    # Restart API service
```

### Rebuild and Redeploy

```bash
make rebuild_deploy     # Rebuild all images and redeploy
```

### View Component Status

```bash
make status            # Show all components
```

### Access MinIO

```bash
make minio_ui
# Navigate to http://localhost:9000
# Credentials: myaccesskey / mysecretkey
```

Browse buckets:
- `models/raw/` - Original downloaded models
- `models/formatted/` - Converted models
- `models/quantized/` - Quantized GGUF files

## Troubleshooting

### Issue: Pods not starting

```bash
kubectl get pods --all-namespaces
kubectl describe pod <pod-name> -n <namespace>
```

### Issue: Workflow failing

```bash
# Check workflow details
kubectl get workflow -n argo
kubectl describe workflow <workflow-name> -n argo

# Check specific step logs
kubectl logs <workflow-step-pod> -n argo
```

### Issue: Operator not creating deployments

```bash
# Check operator logs
make logs_operator

# Check CRD is registered
kubectl get crd modeldeployments.mlpipeline.example.com

# Check RBAC permissions
kubectl get clusterrole ml-pipeline-operator-role -o yaml
```

### Issue: Can't access FastAPI

```bash
# Verify service is running
kubectl get svc fastapi-service
kubectl get pods -l app=fastapi-service

# Check logs
make logs_fastapi
```

### Issue: Model not found in MinIO

```bash
# Access MinIO UI
make minio_ui

# Or use kubectl
kubectl run -it --rm mc-client --image=minio/mc:latest --restart=Never -n minio -- \
  mc alias set myminio http://my-minio:9000 myaccesskey mysecretkey && \
  mc ls myminio/models/quantized/
```

## Cleanup

### Remove all deployments (keep infrastructure)

```bash
make cleanup
```

### Complete cleanup (remove everything)

```bash
make full_reset
```

## Advanced Configuration

### Custom Quantization Types

Supported types: `Q4_0`, `Q4_1`, `Q5_0`, `Q5_1`, `Q8_0`, `Q2_K`, `Q3_K_S`, `Q3_K_M`, `Q3_K_L`, `Q4_K_S`, `Q4_K_M`, `Q5_K_S`, `Q5_K_M`, `Q6_K`

### Scale Deployments

Modify replicas via API:
```bash
# Update ModelDeployment CRD
kubectl patch modeldeployment model-llama-7b -p '{"spec":{"replicas":3}}'
```

### Query Benchmark Data

```bash
kubectl port-forward svc/postgres 5432:5432

# Connect with psql
psql -h localhost -U postgres -d ml_pipeline

# Query benchmarks
SELECT model_name, quantization_type, tokens_per_second, model_size_mb 
FROM model_benchmarks 
ORDER BY timestamp DESC;
```

## Production Considerations

1. **Actual llama.cpp Integration**: Current implementation simulates model processing. In production:
   - Build llama.cpp in workflow step containers
   - Add actual conversion scripts
   - Include real quantization binaries
   - Integrate llama-cpp-python for inference

2. **Security**:
   - Use Kubernetes Secrets for MinIO credentials
   - Enable mTLS in Istio
   - Add authentication to FastAPI
   - Implement RBAC policies

3. **Persistence**:
   - Enable MinIO persistence with PVCs
   - Configure PostgreSQL with proper storage
   - Set up backup strategies

4. **Monitoring**:
   - Add Prometheus metrics
   - Set up Grafana dashboards
   - Configure alerting

5. **Scaling**:
   - Adjust resource limits based on model sizes
   - Configure HPA for model serving
   - Use node selectors for GPU nodes

## Quick Reference

```bash
# Setup everything from scratch
make quick_start

# Access API
make port_forward_fastapi

# View status
make status

# View logs
make logs_operator
make logs_fastapi

# Cleanup
make cleanup

# Full reset
make full_reset
```

## Next Steps

1. Integrate with actual model repositories (HuggingFace, etc.)
2. Add authentication and authorization
3. Implement model versioning
4. Add A/B testing capabilities
5. Set up CI/CD pipeline
6. Configure autoscaling
7. Add model monitoring and observability

---

For questions or issues, check the logs and use `kubectl describe` for detailed diagnostics.
