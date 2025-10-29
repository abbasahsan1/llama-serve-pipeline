#!/bin/bash
# Initialize MinIO buckets and policies

set -e

echo "Waiting for MinIO to be ready..."
kubectl wait --for=condition=ready pod -l app=minio -n minio --timeout=300s

echo "Setting up MinIO client..."
kubectl run -it --rm mc-client --image=minio/mc:latest --restart=Never -n minio -- sh -c "
  mc alias set myminio http://my-minio.minio.svc.cluster.local:9000 myaccesskey mysecretkey
  
  echo 'Creating buckets...'
  mc mb myminio/models --ignore-existing
  mc mb myminio/artifacts --ignore-existing
  
  echo 'Setting bucket policies to public read (for internal use)...'
  mc anonymous set download myminio/models
  mc anonymous set download myminio/artifacts
  
  echo 'Creating bucket structure...'
  mc mb myminio/models/raw --ignore-existing || true
  mc mb myminio/models/formatted --ignore-existing || true
  mc mb myminio/models/quantized --ignore-existing || true
  
  echo 'MinIO setup complete!'
  mc ls myminio
"

echo "MinIO buckets configured successfully!"
