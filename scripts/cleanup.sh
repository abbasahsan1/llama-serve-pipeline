#!/bin/bash
# Cleanup all deployed resources

set -e

echo "Cleaning up ML Pipeline resources..."
echo ""

# Delete FastAPI Service
echo ">>> Deleting FastAPI Service <<<"
kubectl delete -f fastapi-service/deployment.yaml --ignore-not-found=true
echo ""

# Delete Operator
echo ">>> Deleting Operator <<<"
kubectl delete -f operator/deployment.yaml --ignore-not-found=true
echo ""

# Delete all ModelDeployments
echo ">>> Deleting ModelDeployments <<<"
kubectl delete modeldeployments --all -n default --ignore-not-found=true
echo ""

# Delete Istio resources
echo ">>> Deleting Istio resources <<<"
kubectl delete -f manifests/istio/gateway.yaml --ignore-not-found=true
kubectl delete -f manifests/istio/destination-rules.yaml --ignore-not-found=true
echo ""

# Delete Argo resources
echo ">>> Deleting Argo resources <<<"
kubectl delete -f manifests/argo/workflow-template.yaml --ignore-not-found=true
kubectl delete -f manifests/argo/rbac.yaml --ignore-not-found=true
kubectl delete workflows --all -n argo --ignore-not-found=true
echo ""

# Delete CRD
echo ">>> Deleting CRD <<<"
kubectl delete -f manifests/crd/modeldeployment-crd.yaml --ignore-not-found=true
echo ""

# Delete PostgreSQL
echo ">>> Deleting PostgreSQL <<<"
kubectl delete -f manifests/postgres/postgres.yaml --ignore-not-found=true
echo ""

# Delete MinIO setup job
echo ">>> Deleting MinIO setup job <<<"
kubectl delete -f manifests/minio/setup-job.yaml --ignore-not-found=true
echo ""

echo "========================================="
echo "✓ Cleanup complete!"
echo "========================================="
