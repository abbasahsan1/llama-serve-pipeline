#!/bin/bash
# Build all Docker images and push to k3d local registry

set -e

REGISTRY="k3d-local-reg-for-ml:5000"

echo "Building all ML Pipeline images..."
echo "Registry: $REGISTRY"
echo ""

# Function to build and push image
build_and_push() {
    local name=$1
    local dir=$2
    local tag="${REGISTRY}/ml-pipeline-${name}:latest"
    
    echo "========================================="
    echo "Building: $name"
    echo "Directory: $dir"
    echo "Tag: $tag"
    echo "========================================="
    
    docker build -t "$tag" "$dir"
    docker push "$tag"
    
    echo "✓ Built and pushed: $tag"
    echo ""
}

# Build workflow step images
echo ">>> Building Workflow Steps <<<"
build_and_push "fetch" "./workflow-steps/fetch"
build_and_push "format" "./workflow-steps/format"
build_and_push "quantize" "./workflow-steps/quantize"
build_and_push "benchmark" "./workflow-steps/benchmark"

# Build FastAPI service
echo ">>> Building FastAPI Service <<<"
build_and_push "fastapi" "./fastapi-service"

# Build operator
echo ">>> Building Operator <<<"
build_and_push "operator" "./operator"

# Build llama-serve runtime
echo ">>> Building llama-serve Runtime <<<"
build_and_push "llama-serve" "./llama-serve"

echo ""
echo "========================================="
echo "✓ All images built and pushed successfully!"
echo "========================================="
echo ""
echo "Images in registry:"
curl -s http://localhost:5000/v2/_catalog | jq '.'
