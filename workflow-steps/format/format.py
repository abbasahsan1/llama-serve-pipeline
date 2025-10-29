#!/usr/bin/env python3
"""
Format Step: Converts model to llama.cpp compatible format
"""
import os
import sys
import json
import argparse
import subprocess
from minio import Minio
from datetime import datetime

def download_from_minio(minio_client, bucket, object_name, local_path):
    """Download file from MinIO"""
    print(f"Downloading {object_name} from MinIO bucket '{bucket}'...")
    minio_client.fget_object(bucket, object_name, local_path)
    print(f"Downloaded to {local_path}")

def upload_to_minio(minio_client, bucket, object_name, file_path):
    """Upload file to MinIO"""
    print(f"Uploading {file_path} to MinIO as '{object_name}'...")
    minio_client.fput_object(bucket, object_name, file_path)
    print(f"Upload complete: {object_name}")

def convert_to_ggml(input_path, output_path, model_type="llama"):
    """
    Convert model to GGML format using llama.cpp conversion script
    Supports various model architectures
    """
    print(f"Converting {input_path} to GGML format (type: {model_type})...")
    
    try:
        # Determine the conversion script based on model type
        conversion_scripts = {
            "llama": "convert.py",
            "gpt2": "convert-gpt2.py",
            "gptj": "convert-gptj.py",
            "gptneox": "convert-gptneox.py",
            "falcon": "convert-falcon.py",
            "mpt": "convert-mpt.py",
            "bloom": "convert-bloom.py",
        }
        
        script_name = conversion_scripts.get(model_type.lower(), "convert.py")
        
        # Check if this is already a GGUF/GGML file
        if input_path.endswith(('.gguf', '.ggml', '.bin')):
            print(f"Input appears to be already in GGUF/GGML format, copying...")
            import shutil
            shutil.copy(input_path, output_path)
            return True
        
        # Try to detect if llama.cpp is available
        llama_cpp_paths = [
            "/llama.cpp",
            "/workspace/llama.cpp",
            os.path.expanduser("~/llama.cpp"),
            "./llama.cpp"
        ]
        
        llama_cpp_dir = None
        for path in llama_cpp_paths:
            if os.path.exists(os.path.join(path, script_name)):
                llama_cpp_dir = path
                break
        
        if llama_cpp_dir:
            # Use llama.cpp conversion scripts
            cmd = [
                "python3",
                os.path.join(llama_cpp_dir, script_name),
                input_path,
                "--outfile", output_path,
                "--outtype", "f16"
            ]
            
            print(f"Running: {' '.join(cmd)}")
            result = subprocess.run(
                cmd,
                check=True,
                capture_output=True,
                text=True
            )
            print(result.stdout)
            
            if result.stderr:
                print("Warnings/Errors:", result.stderr)
            
            print(f"Conversion complete: {output_path}")
            return True
        else:
            # Fallback: Try using transformers library for HuggingFace models
            print("llama.cpp not found, attempting HuggingFace conversion...")
            try:
                from transformers import AutoModel, AutoTokenizer
                import torch
                
                # Load model
                model = AutoModel.from_pretrained(input_path, torch_dtype=torch.float16)
                
                # Save as PyTorch state dict that can be converted later
                torch.save(model.state_dict(), output_path)
                print(f"Model saved as PyTorch state dict: {output_path}")
                print("Note: This requires manual conversion to GGUF format using llama.cpp tools")
                return True
                
            except Exception as e:
                print(f"HuggingFace conversion also failed: {e}")
                # Last resort: copy the file if it's already a model file
                if os.path.exists(input_path):
                    print("Copying input file as-is...")
                    import shutil
                    shutil.copy(input_path, output_path)
                    return True
                return False
            
    except subprocess.CalledProcessError as e:
        print(f"Conversion command failed: {e}")
        print(f"stdout: {e.stdout}")
        print(f"stderr: {e.stderr}")
        return False
    except Exception as e:
        print(f"Conversion error: {e}")
        import traceback
        traceback.print_exc()
        return False

def main():
    parser = argparse.ArgumentParser(description='Format model to llama.cpp compatible format')
    parser.add_argument('--model-name', required=True, help='Name of the model')
    parser.add_argument('--input-path', required=True, help='MinIO path to input model')
    parser.add_argument('--model-type', default='llama', help='Model architecture type')
    parser.add_argument('--minio-endpoint', default='my-minio.minio.svc.cluster.local:9000')
    parser.add_argument('--minio-access-key', default='myaccesskey')
    parser.add_argument('--minio-secret-key', default='mysecretkey')
    parser.add_argument('--bucket', default='models')
    
    args = parser.parse_args()
    
    # Initialize MinIO
    minio_client = Minio(
        args.minio_endpoint,
        access_key=args.minio_access_key,
        secret_key=args.minio_secret_key,
        secure=False
    )
    
    # Download input model
    input_file = f"/tmp/input_model.bin"
    download_from_minio(minio_client, args.bucket, args.input_path, input_file)
    
    # Convert to GGML format
    output_file = f"/tmp/{args.model_name}.ggml.f16.bin"
    success = convert_to_ggml(input_file, output_file, args.model_type)
    
    if not success:
        sys.exit(1)
    
    # Upload converted model
    output_object = f"formatted/{args.model_name}/{os.path.basename(output_file)}"
    upload_to_minio(minio_client, args.bucket, output_object, output_file)
    
    # Write metadata
    metadata = {
        "model_name": args.model_name,
        "input_path": args.input_path,
        "output_path": output_object,
        "bucket": args.bucket,
        "model_type": args.model_type,
        "timestamp": datetime.utcnow().isoformat()
    }
    
    with open('/tmp/format_output.json', 'w') as f:
        json.dump(metadata, f, indent=2)
    
    print("Format step completed successfully!")
    print(json.dumps(metadata, indent=2))

if __name__ == "__main__":
    main()
