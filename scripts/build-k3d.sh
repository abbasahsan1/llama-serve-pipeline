#!/bin/bash
# Build all Docker images and load into k3d cluster

set -e

REGISTRY="localhost:5000"
CLUSTER="ml-cluster"

echo "Building all ML Pipeline images..."
echo "Registry: $REGISTRY"
echo "Cluster: $CLUSTER"
echo ""

# Function to build and load image
build_and_load() {
    local name=$1
    local dir=$2
    local tag="${REGISTRY}/ml-pipeline-${name}:latest"
    
    echo "========================================="
    echo "Building: $name"
    echo "Directory: $dir"
    echo "Tag: $tag"
    echo "========================================="
    
    docker build -t "$tag" "$dir"
    k3d image import "$tag" -c "$CLUSTER" --keep-tarball
    
    echo "✓ Built and loaded: $tag"
    echo ""
}

# Build workflow step images
echo ">>> Building Workflow Steps <<<"
build_and_load "fetch" "./workflow-steps/fetch"
build_and_load "format" "./workflow-steps/format"
build_and_load "quantize" "./workflow-steps/quantize"
build_and_load "benchmark" "./workflow-steps/benchmark"

# Build FastAPI service
echo ">>> Building FastAPI Service <<<"
build_and_load "fastapi" "./fastapi-service"

# Build operator
echo ">>> Building Operator <<<"
build_and_load "operator" "./operator"

# Build llama-serve runtime
echo ">>> Building llama-serve Runtime <<<"
build_and_load "llama-serve" "./llama-serve"

echo ""
echo "========================================="
echo "✓ All images built and loaded successfully!"
echo "========================================="
echo ""
echo "Images loaded into k3d cluster:"
k3d image list -c "$CLUSTER" | grep ml-pipeline || echo "No ml-pipeline images found"
