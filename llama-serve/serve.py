#!/usr/bin/env python3
"""
Model Serving Runtime: Serves llama.cpp models via HTTP API
Uses llama-cpp-python for real inference
"""
import os
import sys
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from minio import Minio
import logging
from llama_cpp import Llama

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="LLaMA Model Serving",
    description="Production inference API for quantized LLM models using llama.cpp",
    version="1.0.0"
)

# Global model holder
model: Optional[Llama] = None
model_name: Optional[str] = None
model_config: Dict[str, Any] = {}

class CompletionRequest(BaseModel):
    prompt: str = Field(..., description="Input prompt for text generation")
    max_tokens: int = Field(default=100, ge=1, le=4096, description="Maximum tokens to generate")
    temperature: float = Field(default=0.8, ge=0.0, le=2.0, description="Sampling temperature")
    top_p: float = Field(default=0.95, ge=0.0, le=1.0, description="Nucleus sampling threshold")
    top_k: int = Field(default=40, ge=0, description="Top-K sampling parameter")
    repeat_penalty: float = Field(default=1.1, ge=0.0, le=2.0, description="Penalty for repeating tokens")
    stop: Optional[List[str]] = Field(default=None, description="Stop sequences")
    stream: bool = Field(default=False, description="Stream response tokens")
    echo: bool = Field(default=False, description="Echo the prompt in output")

class ChatMessage(BaseModel):
    role: str = Field(..., description="Role: system, user, or assistant")
    content: str = Field(..., description="Message content")

class ChatCompletionRequest(BaseModel):
    messages: List[ChatMessage] = Field(..., description="Chat conversation history")
    max_tokens: int = Field(default=100, ge=1, le=4096)
    temperature: float = Field(default=0.8, ge=0.0, le=2.0)
    top_p: float = Field(default=0.95, ge=0.0, le=1.0)
    stop: Optional[List[str]] = None
    stream: bool = False

@app.on_event("startup")
async def startup_event():
    """Load model on startup"""
    global model, model_name, model_config
    
    # Get configuration from environment
    model_name = os.getenv("MODEL_NAME")
    quant_file = os.getenv("QUANT_FILE")
    minio_endpoint = os.getenv("MINIO_ENDPOINT")
    minio_access_key = os.getenv("MINIO_ACCESS_KEY")
    minio_secret_key = os.getenv("MINIO_SECRET_KEY")
    minio_bucket = os.getenv("MINIO_BUCKET", "models")
    
    # Model parameters
    n_ctx = int(os.getenv("N_CTX", "2048"))
    n_threads = int(os.getenv("N_THREADS", "4"))
    n_batch = int(os.getenv("N_BATCH", "512"))
    n_gpu_layers = int(os.getenv("N_GPU_LAYERS", "0"))
    
    if not model_name or not quant_file:
        logger.error("MODEL_NAME and QUANT_FILE environment variables required")
        sys.exit(1)
    
    logger.info(f"Loading model: {model_name} from {quant_file}")
    logger.info(f"Configuration: ctx={n_ctx}, threads={n_threads}, batch={n_batch}, gpu_layers={n_gpu_layers}")
    
    try:
        # Download model from MinIO
        minio_client = Minio(
            minio_endpoint,
            access_key=minio_access_key,
            secret_key=minio_secret_key,
            secure=False
        )
        
        local_model_path = "/tmp/model.gguf"
        logger.info(f"Downloading from MinIO bucket '{minio_bucket}': {quant_file}")
        minio_client.fget_object(minio_bucket, quant_file, local_model_path)
        
        file_size_mb = os.path.getsize(local_model_path) / (1024 * 1024)
        logger.info(f"Model downloaded ({file_size_mb:.2f} MB): {local_model_path}")
        
        # Load model with llama.cpp
        logger.info("Loading model into llama.cpp...")
        model = Llama(
            model_path=local_model_path,
            n_ctx=n_ctx,
            n_threads=n_threads,
            n_batch=n_batch,
            n_gpu_layers=n_gpu_layers,
            verbose=True
        )
        
        # Store configuration
        model_config = {
            "model_name": model_name,
            "quant_file": quant_file,
            "context_length": n_ctx,
            "threads": n_threads,
            "batch_size": n_batch,
            "gpu_layers": n_gpu_layers
        }
        
        logger.info(f"✓ Model {model_name} loaded successfully and ready for inference")
        
    except Exception as e:
        logger.error(f"Failed to load model: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

@app.get("/")
async def root():
    """Health check"""
    return {
        "service": "llama-serve",
        "model": model_name,
        "status": "ready" if model else "not loaded",
        "config": model_config if model else {}
    }

@app.get("/v1/models")
async def list_models():
    """List available models (OpenAI-compatible endpoint)"""
    if not model:
        raise HTTPException(status_code=503, detail="Model not loaded")
    
    return {
        "object": "list",
        "data": [
            {
                "id": model_name,
                "object": "model",
                "created": 0,
                "owned_by": "local",
                "permission": [],
                "root": model_name,
                "parent": None
            }
        ]
    }

@app.post("/v1/completions")
async def generate_completion(request: CompletionRequest):
    """Generate text completion (OpenAI-compatible endpoint)"""
    if not model:
        raise HTTPException(status_code=503, detail="Model not loaded")
    
    logger.info(f"Completion request - prompt: '{request.prompt[:100]}...', max_tokens: {request.max_tokens}")
    
    try:
        # Generate completion using llama.cpp
        output = model(
            prompt=request.prompt,
            max_tokens=request.max_tokens,
            temperature=request.temperature,
            top_p=request.top_p,
            top_k=request.top_k,
            repeat_penalty=request.repeat_penalty,
            stop=request.stop or [],
            echo=request.echo,
            stream=request.stream
        )
        
        if request.stream:
            raise HTTPException(status_code=501, detail="Streaming not yet implemented")
        
        logger.info(f"Generated {output['usage']['completion_tokens']} tokens")
        
        return {
            "id": f"cmpl-{os.urandom(12).hex()}",
            "object": "text_completion",
            "created": int(os.times().elapsed),
            "model": model_name,
            "choices": [
                {
                    "text": output["choices"][0]["text"],
                    "index": 0,
                    "logprobs": output["choices"][0].get("logprobs"),
                    "finish_reason": output["choices"][0].get("finish_reason", "stop")
                }
            ],
            "usage": output["usage"]
        }
        
    except Exception as e:
        logger.error(f"Generation failed: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Generation error: {str(e)}")

@app.post("/v1/chat/completions")
async def generate_chat_completion(request: ChatCompletionRequest):
    """Generate chat completion (OpenAI-compatible endpoint)"""
    if not model:
        raise HTTPException(status_code=503, detail="Model not loaded")
    
    logger.info(f"Chat completion request - messages: {len(request.messages)}")
    
    try:
        # Convert chat messages to prompt format
        prompt_parts = []
        for msg in request.messages:
            if msg.role == "system":
                prompt_parts.append(f"System: {msg.content}\n")
            elif msg.role == "user":
                prompt_parts.append(f"User: {msg.content}\n")
            elif msg.role == "assistant":
                prompt_parts.append(f"Assistant: {msg.content}\n")
        
        prompt_parts.append("Assistant: ")
        prompt = "".join(prompt_parts)
        
        # Generate response
        output = model(
            prompt=prompt,
            max_tokens=request.max_tokens,
            temperature=request.temperature,
            top_p=request.top_p,
            stop=request.stop or ["\nUser:", "\nSystem:"],
            echo=False
        )
        
        logger.info(f"Generated {output['usage']['completion_tokens']} tokens")
        
        return {
            "id": f"chatcmpl-{os.urandom(12).hex()}",
            "object": "chat.completion",
            "created": int(os.times().elapsed),
            "model": model_name,
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": output["choices"][0]["text"]
                    },
                    "finish_reason": output["choices"][0].get("finish_reason", "stop")
                }
            ],
            "usage": output["usage"]
        }
        
    except Exception as e:
        logger.error(f"Chat generation failed: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Generation error: {str(e)}")

@app.get("/health")
async def health_check():
    """Kubernetes health check endpoint"""
    if model is None:
        raise HTTPException(status_code=503, detail="Model not loaded")
    return {"status": "healthy", "model": model_name}

@app.get("/ready")
async def readiness_check():
    """Kubernetes readiness check endpoint"""
    if model is None:
        raise HTTPException(status_code=503, detail="Model not ready")
    return {"status": "ready", "model": model_name}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        log_level="info",
        access_log=True
    )
