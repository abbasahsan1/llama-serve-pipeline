from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel, HttpUrl
from typing import Optional
import httpx
import yaml
from kubernetes import client, config
from kubernetes.client.rest import ApiException
import os
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="ML Pipeline Control Plane",
    description="Gateway for model processing and deployment",
    version="1.0.0"
)

# Load Kubernetes config
try:
    config.load_incluster_config()
except:
    config.load_kube_config()

# Configuration
ARGO_SERVER = os.getenv("ARGO_SERVER", "argo-server.argo.svc.cluster.local:2746")
ARGO_NAMESPACE = os.getenv("ARGO_NAMESPACE", "argo")
WORKFLOW_TEMPLATE = os.getenv("WORKFLOW_TEMPLATE", "model-processing-pipeline")

# Request Models
class ProcessModelRequest(BaseModel):
    model_url: str
    model_name: str
    quantization: str = "Q4_1"
    model_type: str = "llama"

class DeployModelRequest(BaseModel):
    model_name: str
    quant_file: str
    replicas: int = 1
    resources_cpu: str = "1000m"
    resources_memory: str = "2Gi"

class WorkflowStatus(BaseModel):
    workflow_name: str
    status: str
    message: str

# Helper functions
async def submit_argo_workflow(params: dict) -> dict:
    """Submit workflow to Argo"""
    try:
        # Create workflow from template
        api_instance = client.CustomObjectsApi()
        
        workflow = {
            "apiVersion": "argoproj.io/v1alpha1",
            "kind": "Workflow",
            "metadata": {
                "generateName": f"model-pipeline-{params['model_name']}-",
                "namespace": ARGO_NAMESPACE
            },
            "spec": {
                "workflowTemplateRef": {
                    "name": WORKFLOW_TEMPLATE
                },
                "arguments": {
                    "parameters": [
                        {"name": "model-url", "value": params["model_url"]},
                        {"name": "model-name", "value": params["model_name"]},
                        {"name": "quantization", "value": params["quantization"]},
                        {"name": "model-type", "value": params.get("model_type", "llama")}
                    ]
                }
            }
        }
        
        result = api_instance.create_namespaced_custom_object(
            group="argoproj.io",
            version="v1alpha1",
            namespace=ARGO_NAMESPACE,
            plural="workflows",
            body=workflow
        )
        
        workflow_name = result["metadata"]["name"]
        logger.info(f"Created workflow: {workflow_name}")
        
        return {
            "workflow_name": workflow_name,
            "namespace": ARGO_NAMESPACE,
            "status": "submitted"
        }
    except ApiException as e:
        logger.error(f"Failed to create workflow: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to submit workflow: {str(e)}")

async def create_model_deployment_crd(params: dict) -> dict:
    """Create ModelDeployment CRD"""
    try:
        api_instance = client.CustomObjectsApi()
        
        model_deployment = {
            "apiVersion": "mlpipeline.example.com/v1",
            "kind": "ModelDeployment",
            "metadata": {
                "name": f"model-{params['model_name']}",
                "namespace": "default"
            },
            "spec": {
                "modelName": params["model_name"],
                "quantFile": params["quant_file"],
                "replicas": params.get("replicas", 1),
                "resources": {
                    "cpu": params.get("resources_cpu", "1000m"),
                    "memory": params.get("resources_memory", "2Gi")
                }
            }
        }
        
        result = api_instance.create_namespaced_custom_object(
            group="mlpipeline.example.com",
            version="v1",
            namespace="default",
            plural="modeldeployments",
            body=model_deployment
        )
        
        logger.info(f"Created ModelDeployment: {result['metadata']['name']}")
        
        return {
            "deployment_name": result["metadata"]["name"],
            "namespace": "default",
            "status": "created"
        }
    except ApiException as e:
        logger.error(f"Failed to create ModelDeployment: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to create deployment: {str(e)}")

# API Endpoints
@app.get("/")
async def root():
    """Health check endpoint"""
    return {
        "service": "ML Pipeline Control Plane",
        "status": "running",
        "version": "1.0.0"
    }

@app.post("/process-model")
async def process_model(request: ProcessModelRequest):
    """
    Trigger Argo Workflow to process a model
    Steps: Fetch → Format → Quantize → Benchmark
    """
    logger.info(f"Processing model: {request.model_name}")
    
    params = {
        "model_url": request.model_url,
        "model_name": request.model_name,
        "quantization": request.quantization,
        "model_type": request.model_type
    }
    
    result = await submit_argo_workflow(params)
    
    return {
        "message": "Model processing workflow submitted",
        "workflow_name": result["workflow_name"],
        "namespace": result["namespace"],
        "status": result["status"],
        "track_url": f"http://{ARGO_SERVER}/workflows/{ARGO_NAMESPACE}/{result['workflow_name']}"
    }

@app.get("/workflow/{workflow_name}/status")
async def get_workflow_status(workflow_name: str):
    """Get status of a workflow"""
    try:
        api_instance = client.CustomObjectsApi()
        
        workflow = api_instance.get_namespaced_custom_object(
            group="argoproj.io",
            version="v1alpha1",
            namespace=ARGO_NAMESPACE,
            plural="workflows",
            name=workflow_name
        )
        
        status = workflow.get("status", {})
        phase = status.get("phase", "Unknown")
        message = status.get("message", "")
        
        return {
            "workflow_name": workflow_name,
            "phase": phase,
            "message": message,
            "started_at": status.get("startedAt"),
            "finished_at": status.get("finishedAt")
        }
    except ApiException as e:
        raise HTTPException(status_code=404, detail=f"Workflow not found: {str(e)}")

@app.post("/deploy-model")
async def deploy_model(request: DeployModelRequest):
    """
    Create ModelDeployment CRD
    Operator will watch and deploy llama-serve runtime
    """
    logger.info(f"Deploying model: {request.model_name}")
    
    params = {
        "model_name": request.model_name,
        "quant_file": request.quant_file,
        "replicas": request.replicas,
        "resources_cpu": request.resources_cpu,
        "resources_memory": request.resources_memory
    }
    
    result = await create_model_deployment_crd(params)
    
    return {
        "message": "Model deployment created",
        "deployment_name": result["deployment_name"],
        "namespace": result["namespace"],
        "status": result["status"]
    }

@app.get("/deployments")
async def list_deployments():
    """List all ModelDeployments"""
    try:
        api_instance = client.CustomObjectsApi()
        
        deployments = api_instance.list_namespaced_custom_object(
            group="mlpipeline.example.com",
            version="v1",
            namespace="default",
            plural="modeldeployments"
        )
        
        items = deployments.get("items", [])
        
        return {
            "count": len(items),
            "deployments": [
                {
                    "name": item["metadata"]["name"],
                    "model": item["spec"]["modelName"],
                    "quant_file": item["spec"]["quantFile"],
                    "status": item.get("status", {}).get("phase", "Unknown")
                }
                for item in items
            ]
        }
    except ApiException as e:
        raise HTTPException(status_code=500, detail=f"Failed to list deployments: {str(e)}")

@app.delete("/deployments/{deployment_name}")
async def delete_deployment(deployment_name: str):
    """Delete a ModelDeployment"""
    try:
        api_instance = client.CustomObjectsApi()
        
        api_instance.delete_namespaced_custom_object(
            group="mlpipeline.example.com",
            version="v1",
            namespace="default",
            plural="modeldeployments",
            name=deployment_name
        )
        
        return {
            "message": f"Deployment {deployment_name} deleted",
            "status": "success"
        }
    except ApiException as e:
        raise HTTPException(status_code=404, detail=f"Deployment not found: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
