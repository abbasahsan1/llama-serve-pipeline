#!/bin/bash
# Deploy all components to k3d cluster

set -e

echo "Deploying ML Pipeline components..."
echo ""

# 1. Deploy PostgreSQL
echo ">>> Deploying PostgreSQL <<<"
kubectl apply -f manifests/postgres/postgres.yaml
echo "Waiting for PostgreSQL to be ready..."
kubectl wait --for=condition=ready pod -l app=postgres --timeout=300s
echo "✓ PostgreSQL deployed"
echo ""

# 2. Setup MinIO buckets
echo ">>> Setting up MinIO buckets <<<"
kubectl apply -f manifests/minio/setup-job.yaml
kubectl wait --for=condition=complete job/minio-setup -n minio --timeout=120s
echo "✓ MinIO buckets configured"
echo ""

# 3. Deploy CRD
echo ">>> Deploying ModelDeployment CRD <<<"
kubectl apply -f manifests/crd/modeldeployment-crd.yaml
echo "✓ CRD deployed"
echo ""

# 4. Deploy Argo RBAC
echo ">>> Deploying Argo Workflow RBAC <<<"
kubectl apply -f manifests/argo/rbac.yaml
echo "✓ Argo RBAC configured"
echo ""

# 5. Register Argo Workflow Template
echo ">>> Registering Argo Workflow Template <<<"
kubectl apply -f manifests/argo/workflow-template.yaml
echo "✓ Workflow template registered"
echo ""

# 6. Deploy Operator
echo ">>> Deploying Kopf Operator <<<"
kubectl apply -f operator/deployment.yaml
echo "Waiting for operator to be ready..."
kubectl wait --for=condition=available deployment/ml-pipeline-operator --timeout=180s
echo "✓ Operator deployed"
echo ""

# 7. Deploy FastAPI Service
echo ">>> Deploying FastAPI Service <<<"
kubectl apply -f fastapi-service/deployment.yaml
echo "Waiting for FastAPI service to be ready..."
kubectl wait --for=condition=available deployment/fastapi-service --timeout=180s
echo "✓ FastAPI service deployed"
echo ""

# 8. Deploy Istio Gateway
echo ">>> Deploying Istio Gateway and VirtualService <<<"
kubectl apply -f manifests/istio/gateway.yaml
kubectl apply -f manifests/istio/destination-rules.yaml
echo "✓ Istio networking configured"
echo ""

echo "========================================="
echo "✓ All components deployed successfully!"
echo "========================================="
echo ""

echo "Component Status:"
echo ""
echo "PostgreSQL:"
kubectl get pods -l app=postgres
echo ""
echo "Operator:"
kubectl get pods -l app=ml-pipeline-operator
echo ""
echo "FastAPI Service:"
kubectl get pods -l app=fastapi-service
echo ""
echo "Argo Workflows:"
kubectl get workflowtemplates -n argo
echo ""

# Get Istio Gateway endpoint
GATEWAY_URL=$(kubectl get svc istio-ingressgateway -n istio-system -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
if [ -z "$GATEWAY_URL" ]; then
    GATEWAY_URL="localhost"
fi

echo ""
echo "========================================="
echo "Access Points:"
echo "========================================="
echo "FastAPI Control Plane: http://$GATEWAY_URL"
echo "Argo UI: kubectl port-forward -n argo svc/argo-server 2746:2746"
echo "MinIO Console: kubectl port-forward -n minio svc/my-minio 9000:9000"
echo ""
