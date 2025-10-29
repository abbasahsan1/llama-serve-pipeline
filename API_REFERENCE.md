# API Reference

Complete REST API documentation for the ML Pipeline Control Plane.

## Base URL

```
http://localhost:8080
```

When running in-cluster:
```
http://fastapi-service.default.svc.cluster.local:8080
```

---

## Endpoints

### 1. Health Check

**GET** `/`

Check if the service is running.

**Response**
```json
{
  "service": "ML Pipeline Control Plane",
  "status": "running",
  "version": "1.0.0"
}
```

---

### 2. Process Model

**POST** `/process-model`

Submit a model for processing through the Argo Workflow pipeline.

**Request Body**
```json
{
  "model_url": "string",           // Required: URL to download model
  "model_name": "string",          // Required: Name for the model
  "quantization": "string",        // Optional: Default "Q4_1"
  "model_type": "string"           // Optional: Default "llama"
}
```

**Quantization Options**
- `Q4_0`, `Q4_1` - 4-bit quantization (smallest, fastest)
- `Q5_0`, `Q5_1` - 5-bit quantization
- `Q8_0` - 8-bit quantization
- `Q2_K`, `Q3_K_S`, `Q3_K_M`, `Q3_K_L` - K-quant variants
- `Q4_K_S`, `Q4_K_M`, `Q5_K_S`, `Q5_K_M`, `Q6_K` - More K-quant variants

**Example Request**
```bash
curl -X POST http://localhost:8080/process-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_url": "https://huggingface.co/meta-llama/Llama-2-7b/resolve/main/consolidated.00.pth",
    "model_name": "llama-2-7b",
    "quantization": "Q4_1",
    "model_type": "llama"
  }'
```

**Response**
```json
{
  "message": "Model processing workflow submitted",
  "workflow_name": "model-pipeline-llama-2-7b-abc123",
  "namespace": "argo",
  "status": "submitted",
  "track_url": "http://argo-server.argo.svc.cluster.local:2746/workflows/argo/model-pipeline-llama-2-7b-abc123"
}
```

**Status Codes**
- `200` - Success
- `500` - Internal server error (workflow submission failed)

---

### 3. Get Workflow Status

**GET** `/workflow/{workflow_name}/status`

Check the status of a submitted workflow.

**Path Parameters**
- `workflow_name` (string, required) - Name of the workflow to check

**Example Request**
```bash
curl http://localhost:8080/workflow/model-pipeline-llama-2-7b-abc123/status
```

**Response**
```json
{
  "workflow_name": "model-pipeline-llama-2-7b-abc123",
  "phase": "Succeeded",
  "message": "Workflow completed successfully",
  "started_at": "2025-10-20T10:30:00Z",
  "finished_at": "2025-10-20T10:45:00Z"
}
```

**Workflow Phases**
- `Pending` - Workflow queued
- `Running` - Workflow executing
- `Succeeded` - Workflow completed successfully
- `Failed` - Workflow failed
- `Error` - Workflow error

**Status Codes**
- `200` - Success
- `404` - Workflow not found

---

### 4. Deploy Model

**POST** `/deploy-model`

Create a ModelDeployment CRD to deploy a processed model.

**Request Body**
```json
{
  "model_name": "string",          // Required: Name of the model
  "quant_file": "string",          // Required: Path to GGUF in MinIO
  "replicas": 1,                   // Optional: Number of replicas
  "resources_cpu": "1000m",        // Optional: CPU request/limit
  "resources_memory": "2Gi"        // Optional: Memory request/limit
}
```

**Example Request**
```bash
curl -X POST http://localhost:8080/deploy-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_name": "llama-2-7b",
    "quant_file": "quantized/llama-2-7b/llama-2-7b.Q4_1.gguf",
    "replicas": 2,
    "resources_cpu": "2000m",
    "resources_memory": "4Gi"
  }'
```

**Response**
```json
{
  "message": "Model deployment created",
  "deployment_name": "model-llama-2-7b",
  "namespace": "default",
  "status": "created"
}
```

**Status Codes**
- `200` - Success
- `500` - Internal server error (deployment creation failed)

---

### 5. List Model Deployments

**GET** `/deployments`

List all ModelDeployment resources.

**Example Request**
```bash
curl http://localhost:8080/deployments
```

**Response**
```json
{
  "count": 2,
  "deployments": [
    {
      "name": "model-llama-2-7b",
      "model": "llama-2-7b",
      "quant_file": "quantized/llama-2-7b/llama-2-7b.Q4_1.gguf",
      "status": "Running"
    },
    {
      "name": "model-gpt-j-6b",
      "model": "gpt-j-6b",
      "quant_file": "quantized/gpt-j-6b/gpt-j-6b.Q5_0.gguf",
      "status": "Running"
    }
  ]
}
```

**Status Codes**
- `200` - Success
- `500` - Internal server error

---

### 6. Delete Model Deployment

**DELETE** `/deployments/{deployment_name}`

Delete a ModelDeployment resource.

**Path Parameters**
- `deployment_name` (string, required) - Name of the deployment to delete

**Example Request**
```bash
curl -X DELETE http://localhost:8080/deployments/model-llama-2-7b
```

**Response**
```json
{
  "message": "Deployment model-llama-2-7b deleted",
  "status": "success"
}
```

**Status Codes**
- `200` - Success
- `404` - Deployment not found
- `500` - Internal server error

---

## Model Serving API

Once a model is deployed via operator, it exposes its own inference API.

### Base URL Pattern

```
http://llama-serve-{model_name}.default.svc.cluster.local:8000
```

For local testing:
```bash
kubectl port-forward svc/llama-serve-{model_name} 8000:8000
```

---

### 1. Model Health Check

**GET** `/`

Check if the model is loaded and ready.

**Example Request**
```bash
curl http://localhost:8000/
```

**Response**
```json
{
  "service": "llama-serve",
  "model": "llama-2-7b",
  "status": "ready",
  "model_path": "quantized/llama-2-7b/llama-2-7b.Q4_1.gguf"
}
```

---

### 2. Health Endpoint

**GET** `/health`

Kubernetes health check endpoint.

**Response**
```json
{
  "status": "healthy"
}
```

**Status Codes**
- `200` - Model loaded and healthy
- `503` - Model not loaded yet

---

### 3. Run Inference

**POST** `/inference`

Run inference on the loaded model.

**Request Body**
```json
{
  "prompt": "string",              // Required: Input prompt
  "max_tokens": 128,               // Optional: Max tokens to generate
  "temperature": 0.7,              // Optional: Sampling temperature
  "top_p": 0.9                     // Optional: Nucleus sampling
}
```

**Example Request**
```bash
curl -X POST http://localhost:8000/inference \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "Explain quantum computing in simple terms:",
    "max_tokens": 256,
    "temperature": 0.7,
    "top_p": 0.9
  }'
```

**Response**
```json
{
  "model": "llama-2-7b",
  "generated_text": "Quantum computing is...",
  "tokens_generated": 256
}
```

---

### 4. OpenAI-Compatible Completions

**POST** `/v1/completions`

OpenAI-compatible completions endpoint.

**Request Body**
```json
{
  "prompt": "string",
  "max_tokens": 128,
  "temperature": 0.7
}
```

**Response**
```json
{
  "model": "llama-2-7b",
  "choices": [
    {
      "text": "Generated text...",
      "index": 0,
      "finish_reason": "length"
    }
  ],
  "usage": {
    "prompt_tokens": 5,
    "completion_tokens": 128,
    "total_tokens": 133
  }
}
```

---

### 5. Model Information

**GET** `/model-info`

Get information about the loaded model.

**Example Request**
```bash
curl http://localhost:8000/model-info
```

**Response**
```json
{
  "model_name": "llama-2-7b",
  "quant_file": "quantized/llama-2-7b/llama-2-7b.Q4_1.gguf",
  "model_size_mb": 3825.67,
  "model_path": "/tmp/llama-2-7b.Q4_1.gguf",
  "status": "loaded"
}
```

---

## Error Responses

All endpoints return errors in the following format:

```json
{
  "detail": "Error message describing what went wrong"
}
```

**Common Status Codes**
- `400` - Bad Request (invalid parameters)
- `404` - Not Found
- `500` - Internal Server Error
- `503` - Service Unavailable (model not loaded)

---

## Complete Example Workflow

### 1. Process a new model
```bash
# Submit for processing
curl -X POST http://localhost:8080/process-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_url": "https://example.com/model.bin",
    "model_name": "my-model",
    "quantization": "Q4_1"
  }'

# Response: {"workflow_name": "model-pipeline-my-model-xyz"}
```

### 2. Monitor progress
```bash
# Check workflow status
curl http://localhost:8080/workflow/model-pipeline-my-model-xyz/status

# Or watch in Argo UI
kubectl port-forward -n argo svc/argo-server 2746:2746
# Visit: http://localhost:2746
```

### 3. Deploy the model
```bash
curl -X POST http://localhost:8080/deploy-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_name": "my-model",
    "quant_file": "quantized/my-model/my-model.Q4_1.gguf",
    "replicas": 1
  }'
```

### 4. Access the model
```bash
# Port-forward to model service
kubectl port-forward svc/llama-serve-my-model 8000:8000

# Run inference
curl -X POST http://localhost:8000/inference \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "Hello, how are you?",
    "max_tokens": 100
  }'
```

### 5. List and manage
```bash
# List all deployments
curl http://localhost:8080/deployments

# Delete when done
curl -X DELETE http://localhost:8080/deployments/model-my-model
```

---

## Rate Limits

Currently no rate limits are enforced. In production, consider:
- Implementing rate limiting middleware
- Setting request timeouts
- Configuring resource quotas at the namespace level

---

## Authentication

Current implementation has no authentication. For production:

1. Add API key authentication
2. Implement JWT tokens
3. Use Istio AuthorizationPolicy
4. Configure OAuth2/OIDC

Example with API key:
```bash
curl -X POST http://localhost:8080/process-model \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '...'
```

---

## Webhooks (Future)

Consider implementing webhooks for async notifications:

```json
{
  "webhook_url": "https://your-service.com/webhook",
  "events": ["workflow.completed", "deployment.ready"]
}
```
