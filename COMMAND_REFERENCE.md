# 🎮 Command Reference Card

Quick reference for all available commands in the ML Pipeline.

---

## 🚀 Quick Start

```bash
make quick_start              # Complete setup from scratch
make status                   # Check all component status
make port_forward_fastapi     # Access API at localhost:8080
make test                     # Run end-to-end tests
```

---

## 📦 Cluster Management

```bash
make cluster-setup            # Create k3d cluster + registry
make cluster_setup_info       # Display cluster information
make cluster-delete           # Delete cluster and registry
```

---

## 🏗️ Infrastructure Installation

```bash
make install_all              # Install all infrastructure (10 min)
make install_istio            # Install Istio service mesh
make install_argo             # Install Argo Workflows
make install_minio            # Install MinIO object storage
make install_postgres         # Install PostgreSQL database
make setup_minio_buckets      # Initialize MinIO buckets
```

---

## 🐳 Build Commands

```bash
make build_all                # Build all Docker images
make build_fetch              # Build fetch step image
make build_format             # Build format step image
make build_quantize           # Build quantize step image
make build_benchmark          # Build benchmark step image
make build_fastapi            # Build FastAPI service
make build_operator           # Build Kopf operator
make build_serve              # Build llama-serve runtime
make list_images              # List images in local registry
```

---

## 🚢 Deployment Commands

```bash
make deploy_all               # Deploy all components
make deploy_crd               # Deploy ModelDeployment CRD
make deploy_operator          # Deploy Kopf operator
make deploy_fastapi           # Deploy FastAPI service
make deploy_istio_gateway     # Deploy Istio gateway/routing
make register_workflow        # Register Argo workflow template
```

---

## 🔍 Operations & Monitoring

```bash
make status                   # Show status of all components
make logs_operator            # View operator logs (follow)
make logs_fastapi             # View FastAPI logs (follow)
make logs_postgres            # View PostgreSQL logs
```

---

## 🌐 Port Forwarding (Access Services)

```bash
make port_forward_fastapi     # FastAPI → localhost:8080
make argo_ui                  # Argo UI → localhost:2746
make minio_ui                 # MinIO Console → localhost:9000
```

---

## 🧪 Testing

```bash
make test                     # Run end-to-end tests
make test_port_forward        # Setup port-forward for testing
```

---

## 🧹 Cleanup

```bash
make cleanup                  # Remove all deployed resources
make cleanup_workflows        # Delete all Argo workflows
make cleanup_deployments      # Delete all model deployments
make full_reset               # Complete cleanup + delete cluster
```

---

## 🔧 Development Commands

```bash
make rebuild_deploy           # Rebuild all images and redeploy
make restart_operator         # Restart operator deployment
make restart_fastapi          # Restart FastAPI deployment
```

---

## 🎯 Common Workflows

### First Time Setup
```bash
make cluster-setup
make install_all
make build_all
make deploy_all
make status
```

### Daily Development
```bash
# Make code changes
make build_operator           # Rebuild changed component
make restart_operator         # Deploy changes
make logs_operator            # Check logs
```

### Testing a Change
```bash
make build_fastapi
make restart_fastapi
make port_forward_fastapi
# In another terminal:
curl http://localhost:8080/
```

### Debugging
```bash
make status                   # Check what's running
make logs_operator            # Check operator
make logs_fastapi             # Check API
kubectl get pods --all-namespaces
kubectl describe pod <pod-name>
```

### Complete Reset
```bash
make full_reset
make quick_start
```

---

## 🌐 API Endpoints

Once `make port_forward_fastapi` is running:

### Process a Model
```bash
curl -X POST http://localhost:8080/process-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_url": "https://example.com/model.bin",
    "model_name": "my-model",
    "quantization": "Q4_1"
  }'
```

### Check Workflow Status
```bash
curl http://localhost:8080/workflow/{workflow-name}/status
```

### Deploy a Model
```bash
curl -X POST http://localhost:8080/deploy-model \
  -H "Content-Type: application/json" \
  -d '{
    "model_name": "my-model",
    "quant_file": "quantized/my-model/my-model.Q4_1.gguf"
  }'
```

### List Deployments
```bash
curl http://localhost:8080/deployments
```

### Delete Deployment
```bash
curl -X DELETE http://localhost:8080/deployments/model-my-model
```

---

## 🔍 Kubectl Commands

### Check Pods
```bash
kubectl get pods --all-namespaces
kubectl get pods -l app=ml-pipeline-operator
kubectl get pods -l app=fastapi-service
kubectl logs <pod-name> -f
kubectl describe pod <pod-name>
```

### Check Workflows
```bash
kubectl get workflows -n argo
kubectl get workflowtemplates -n argo
kubectl describe workflow <workflow-name> -n argo
kubectl logs -n argo <workflow-pod>
```

### Check Model Deployments
```bash
kubectl get modeldeployments
kubectl describe modeldeployment <name>
kubectl get svc | grep llama-serve
```

### Check CRDs
```bash
kubectl get crd
kubectl get crd modeldeployments.mlpipeline.example.com -o yaml
```

### Port Forward to Model
```bash
kubectl port-forward svc/llama-serve-{model-name} 8000:8000
```

---

## 🎛️ MinIO Commands

### Access MinIO Console
```bash
make minio_ui
# Visit: http://localhost:9000
# Credentials: myaccesskey / mysecretkey
```

### Manual MinIO Operations
```bash
kubectl run -it --rm mc-client --image=minio/mc --restart=Never -n minio -- sh

# Inside pod:
mc alias set myminio http://my-minio:9000 myaccesskey mysecretkey
mc ls myminio/models/
mc ls myminio/models/quantized/
mc cat myminio/models/quantized/my-model/my-model.Q4_1.gguf
```

---

## 📊 PostgreSQL Commands

### Connect to PostgreSQL
```bash
kubectl port-forward svc/postgres 5432:5432

# In another terminal:
psql -h localhost -U postgres -d ml_pipeline
```

### Query Benchmarks
```sql
SELECT model_name, quantization_type, tokens_per_second 
FROM model_benchmarks 
ORDER BY timestamp DESC;
```

### Check Tables
```sql
\dt
\d model_benchmarks
SELECT COUNT(*) FROM model_benchmarks;
```

---

## 🔧 Argo Workflows Commands

### Access Argo UI
```bash
make argo_ui
# Visit: http://localhost:2746
```

### List Workflows
```bash
kubectl get workflows -n argo
```

### Watch Workflow
```bash
kubectl logs -n argo -f <workflow-pod-name>
```

### Delete Workflows
```bash
kubectl delete workflow <workflow-name> -n argo
make cleanup_workflows  # Delete all
```

---

## 🐛 Troubleshooting Commands

### Check Everything
```bash
make status
kubectl get pods --all-namespaces
kubectl get svc --all-namespaces
```

### Component Not Starting
```bash
kubectl describe pod <pod-name>
kubectl logs <pod-name>
kubectl get events --sort-by='.lastTimestamp'
```

### Workflow Failing
```bash
kubectl get workflows -n argo
kubectl describe workflow <name> -n argo
kubectl logs -n argo <step-pod-name>
```

### Operator Issues
```bash
make logs_operator
kubectl get pods -l app=ml-pipeline-operator
kubectl describe pod <operator-pod>
```

### API Not Accessible
```bash
kubectl get svc fastapi-service
kubectl get pods -l app=fastapi-service
make logs_fastapi
make restart_fastapi
```

### Complete Reset
```bash
make cleanup
make full_reset
make quick_start
```

---

## 📚 Documentation Files

```bash
cat README.md                      # Project overview
cat STEP_BY_STEP_GUIDE.md         # Detailed walkthrough
cat QUICKSTART.md                  # Quick reference
cat API_REFERENCE.md               # Complete API docs
cat ARCHITECTURE.md                # System diagrams
cat PROJECT_STRUCTURE.md           # Component details
cat IMPLEMENTATION_SUMMARY.md      # What was built
cat COMMAND_REFERENCE.md           # This file
```

---

## 🎯 Most Used Commands

```bash
# Setup
make quick_start

# Access
make port_forward_fastapi

# Monitor
make status
make logs_operator
make logs_fastapi

# Test
make test

# Rebuild after changes
make build_operator
make restart_operator

# Cleanup
make cleanup
```

---

## 💡 Pro Tips

1. **Always check status first**: `make status`
2. **Use port-forwarding for local access**: Keep terminal open
3. **Monitor logs when debugging**: `make logs_operator -f`
4. **Check Argo UI for workflows**: `make argo_ui`
5. **Browse MinIO for artifacts**: `make minio_ui`
6. **Use kubectl describe for details**: Shows events and errors
7. **Test changes incrementally**: Build → Deploy → Test
8. **Keep documentation handy**: All .md files in project root

---

## 🆘 Help Commands

```bash
make help                         # Show all Makefile targets
kubectl --help                    # Kubectl help
kubectl <command> --help          # Specific command help
```

---

## 🎓 Learning Path Commands

```bash
# Day 1: Setup and exploration
make quick_start
make status
make argo_ui
make minio_ui

# Day 2: Process your first model
make port_forward_fastapi
# Use API to process model
make argo_ui  # Watch progress

# Day 3: Deploy and test
# Use API to deploy model
kubectl get modeldeployments
kubectl port-forward svc/llama-serve-{model} 8000:8000

# Day 4: Modify and rebuild
# Edit operator/operator.py
make build_operator
make restart_operator
make logs_operator

# Day 5: Advanced operations
kubectl get workflows -n argo
psql queries for benchmarks
Istio traffic management
```

---

**Quick access**: Run `make help` anytime to see all available commands!
