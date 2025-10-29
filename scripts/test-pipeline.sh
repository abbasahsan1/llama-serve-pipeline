#!/bin/bash
# Test the ML Pipeline with a sample model

set -e

# Get the gateway URL
GATEWAY_URL="localhost:8080"

echo "Testing ML Pipeline..."
echo "Gateway URL: $GATEWAY_URL"
echo ""

# Check if FastAPI service is accessible
echo ">>> Checking FastAPI service health <<<"
curl -f http://$GATEWAY_URL/ || {
    echo "Error: FastAPI service not accessible"
    echo "Tip: Run 'kubectl port-forward svc/fastapi-service 8080:8080' first"
    exit 1
}
echo "✓ FastAPI service is accessible"
echo ""

# Test 1: Process a model
echo ">>> Test 1: Process Model Workflow <<<"
echo "Submitting model processing request..."

WORKFLOW_RESPONSE=$(curl -s -X POST http://$GATEWAY_URL/process-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_url": "https://example.com/model.bin",
    "model_name": "test-model",
    "quantization": "Q4_1",
    "model_type": "llama"
  }')

echo "$WORKFLOW_RESPONSE" | jq '.'

WORKFLOW_NAME=$(echo "$WORKFLOW_RESPONSE" | jq -r '.workflow_name')
echo ""
echo "Workflow submitted: $WORKFLOW_NAME"
echo ""

# Wait a bit and check workflow status
sleep 5
echo ">>> Checking workflow status <<<"
curl -s http://$GATEWAY_URL/workflow/$WORKFLOW_NAME/status | jq '.'
echo ""

# Test 2: Deploy a model
echo ">>> Test 2: Deploy Model <<<"
echo "Creating ModelDeployment..."

DEPLOY_RESPONSE=$(curl -s -X POST http://$GATEWAY_URL/deploy-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_name": "test-model",
    "quant_file": "quantized/test-model/test-model.Q4_1.gguf",
    "replicas": 1
  }')

echo "$DEPLOY_RESPONSE" | jq '.'
echo ""

# Wait for deployment
sleep 10

# Test 3: List deployments
echo ">>> Test 3: List Deployments <<<"
curl -s http://$GATEWAY_URL/deployments | jq '.'
echo ""

# Test 4: Check ModelDeployment CRD
echo ">>> Test 4: Check ModelDeployment CRD <<<"
kubectl get modeldeployments
echo ""

echo "========================================="
echo "✓ Tests complete!"
echo "========================================="
echo ""
echo "Next steps:"
echo "1. Monitor workflow: argo watch $WORKFLOW_NAME -n argo"
echo "2. Check operator logs: kubectl logs -l app=ml-pipeline-operator -f"
echo "3. Check deployed services: kubectl get svc | grep llama-serve"
