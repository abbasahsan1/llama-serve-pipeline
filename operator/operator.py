#!/usr/bin/env python3
"""
Kopf Operator for ModelDeployment CRD
Watches for ModelDeployment resources and deploys llama-serve runtimes
"""
import kopf
import kubernetes
import logging
from minio import Minio
import os
import tempfile

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# MinIO configuration
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "my-minio.minio.svc.cluster.local:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "myaccesskey")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "mysecretkey")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "models")

# Image registry
REGISTRY = os.getenv("REGISTRY", "k3d-local-reg-for-ml:5000")
SERVE_IMAGE = f"{REGISTRY}/ml-pipeline-llama-serve:latest"


def get_minio_client():
    """Create MinIO client"""
    return Minio(
        MINIO_ENDPOINT,
        access_key=MINIO_ACCESS_KEY,
        secret_key=MINIO_SECRET_KEY,
        secure=False
    )


@kopf.on.create('mlpipeline.example.com', 'v1', 'modeldeployments')
def create_deployment(spec, name, namespace, logger, **kwargs):
    """
    Handler for ModelDeployment creation
    Creates Deployment and Service for llama-serve runtime
    """
    logger.info(f"Creating deployment for model: {spec['modelName']}")
    
    model_name = spec['modelName']
    quant_file = spec['quantFile']
    replicas = spec.get('replicas', 1)
    resources = spec.get('resources', {})
    
    # Verify model exists in MinIO
    try:
        minio_client = get_minio_client()
        minio_client.stat_object(MINIO_BUCKET, quant_file)
        logger.info(f"Verified model exists in MinIO: {quant_file}")
    except Exception as e:
        logger.error(f"Model not found in MinIO: {e}")
        raise kopf.PermanentError(f"Model file not found: {quant_file}")
    
    # Create Kubernetes resources
    api_apps = kubernetes.client.AppsV1Api()
    api_core = kubernetes.client.CoreV1Api()
    
    deployment_name = f"llama-serve-{model_name}"
    service_name = f"llama-serve-{model_name}"
    
    # Define Deployment
    deployment = kubernetes.client.V1Deployment(
        metadata=kubernetes.client.V1ObjectMeta(
            name=deployment_name,
            namespace=namespace,
            labels={
                "app": deployment_name,
                "model": model_name,
                "managed-by": "ml-pipeline-operator"
            }
        ),
        spec=kubernetes.client.V1DeploymentSpec(
            replicas=replicas,
            selector=kubernetes.client.V1LabelSelector(
                match_labels={"app": deployment_name}
            ),
            template=kubernetes.client.V1PodTemplateSpec(
                metadata=kubernetes.client.V1ObjectMeta(
                    labels={"app": deployment_name, "model": model_name}
                ),
                spec=kubernetes.client.V1PodSpec(
                    containers=[
                        kubernetes.client.V1Container(
                            name="llama-serve",
                            image=SERVE_IMAGE,
                            image_pull_policy="Always",
                            ports=[kubernetes.client.V1ContainerPort(container_port=8000)],
                            env=[
                                kubernetes.client.V1EnvVar(name="MODEL_NAME", value=model_name),
                                kubernetes.client.V1EnvVar(name="QUANT_FILE", value=quant_file),
                                kubernetes.client.V1EnvVar(name="MINIO_ENDPOINT", value=MINIO_ENDPOINT),
                                kubernetes.client.V1EnvVar(name="MINIO_ACCESS_KEY", value=MINIO_ACCESS_KEY),
                                kubernetes.client.V1EnvVar(name="MINIO_SECRET_KEY", value=MINIO_SECRET_KEY),
                                kubernetes.client.V1EnvVar(name="MINIO_BUCKET", value=MINIO_BUCKET),
                            ],
                            resources=kubernetes.client.V1ResourceRequirements(
                                requests={
                                    "cpu": resources.get('cpu', '1000m'),
                                    "memory": resources.get('memory', '2Gi')
                                },
                                limits={
                                    "cpu": resources.get('cpu', '1000m'),
                                    "memory": resources.get('memory', '2Gi')
                                }
                            )
                        )
                    ]
                )
            )
        )
    )
    
    # Create Deployment
    try:
        api_apps.create_namespaced_deployment(namespace=namespace, body=deployment)
        logger.info(f"Created Deployment: {deployment_name}")
    except kubernetes.client.rest.ApiException as e:
        if e.status == 409:  # Already exists
            logger.warning(f"Deployment {deployment_name} already exists, updating...")
            api_apps.patch_namespaced_deployment(
                name=deployment_name, namespace=namespace, body=deployment
            )
        else:
            raise
    
    # Define Service
    service = kubernetes.client.V1Service(
        metadata=kubernetes.client.V1ObjectMeta(
            name=service_name,
            namespace=namespace,
            labels={"app": deployment_name, "model": model_name}
        ),
        spec=kubernetes.client.V1ServiceSpec(
            selector={"app": deployment_name},
            ports=[
                kubernetes.client.V1ServicePort(
                    protocol="TCP",
                    port=8000,
                    target_port=8000
                )
            ],
            type="ClusterIP"
        )
    )
    
    # Create Service
    try:
        api_core.create_namespaced_service(namespace=namespace, body=service)
        logger.info(f"Created Service: {service_name}")
    except kubernetes.client.rest.ApiException as e:
        if e.status == 409:  # Already exists
            logger.warning(f"Service {service_name} already exists")
        else:
            raise
    
    endpoint = f"http://{service_name}.{namespace}.svc.cluster.local:8000"
    
    # Update status
    return {
        'phase': 'Running',
        'message': f'Model deployment created successfully',
        'deploymentName': deployment_name,
        'serviceName': service_name,
        'endpoint': endpoint
    }


@kopf.on.delete('mlpipeline.example.com', 'v1', 'modeldeployments')
def delete_deployment(spec, name, namespace, logger, **kwargs):
    """
    Handler for ModelDeployment deletion
    Cleans up associated Deployment and Service
    """
    logger.info(f"Deleting deployment for model: {spec['modelName']}")
    
    model_name = spec['modelName']
    deployment_name = f"llama-serve-{model_name}"
    service_name = f"llama-serve-{model_name}"
    
    api_apps = kubernetes.client.AppsV1Api()
    api_core = kubernetes.client.CoreV1Api()
    
    # Delete Deployment
    try:
        api_apps.delete_namespaced_deployment(
            name=deployment_name,
            namespace=namespace,
            body=kubernetes.client.V1DeleteOptions()
        )
        logger.info(f"Deleted Deployment: {deployment_name}")
    except kubernetes.client.rest.ApiException as e:
        if e.status != 404:
            logger.error(f"Failed to delete Deployment: {e}")
    
    # Delete Service
    try:
        api_core.delete_namespaced_service(
            name=service_name,
            namespace=namespace,
            body=kubernetes.client.V1DeleteOptions()
        )
        logger.info(f"Deleted Service: {service_name}")
    except kubernetes.client.rest.ApiException as e:
        if e.status != 404:
            logger.error(f"Failed to delete Service: {e}")
    
    logger.info(f"Cleanup complete for model: {model_name}")


@kopf.on.update('mlpipeline.example.com', 'v1', 'modeldeployments')
def update_deployment(spec, old, new, name, namespace, logger, **kwargs):
    """
    Handler for ModelDeployment updates
    Updates replica count or resources
    """
    logger.info(f"Updating deployment for model: {spec['modelName']}")
    
    model_name = spec['modelName']
    deployment_name = f"llama-serve-{model_name}"
    
    api_apps = kubernetes.client.AppsV1Api()
    
    # Get current deployment
    try:
        deployment = api_apps.read_namespaced_deployment(
            name=deployment_name, namespace=namespace
        )
        
        # Update replicas if changed
        new_replicas = spec.get('replicas', 1)
        if deployment.spec.replicas != new_replicas:
            deployment.spec.replicas = new_replicas
            api_apps.patch_namespaced_deployment(
                name=deployment_name, namespace=namespace, body=deployment
            )
            logger.info(f"Updated replicas to {new_replicas}")
        
        return {'phase': 'Running', 'message': 'Deployment updated'}
    except kubernetes.client.rest.ApiException as e:
        logger.error(f"Failed to update deployment: {e}")
        raise


if __name__ == "__main__":
    # Run the operator
    kopf.run()
