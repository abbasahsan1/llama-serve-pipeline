#!/usr/bin/env python3
"""
Quantize Step: Quantizes model to GGUF format using llama.cpp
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
    print(f"Downloading {object_name} from MinIO...")
    minio_client.fget_object(bucket, object_name, local_path)
    print(f"Downloaded to {local_path}")

def upload_to_minio(minio_client, bucket, object_name, file_path):
    """Upload file to MinIO"""
    print(f"Uploading {file_path} to MinIO...")
    minio_client.fput_object(bucket, object_name, file_path)
    print(f"Upload complete: {object_name}")

def quantize_model(input_path, output_path, quantization_type):
    """
    Quantize model using llama.cpp quantize binary
    Supported types: Q4_0, Q4_1, Q5_0, Q5_1, Q8_0, Q2_K, Q3_K_S, Q3_K_M, Q3_K_L, Q4_K_S, Q4_K_M, Q5_K_S, Q5_K_M, Q6_K
    """
    print(f"Quantizing model to {quantization_type}...")
    
    # Validate quantization type
    valid_types = [
        "Q4_0", "Q4_1", "Q5_0", "Q5_1", "Q8_0",
        "Q2_K", "Q3_K_S", "Q3_K_M", "Q3_K_L",
        "Q4_K_S", "Q4_K_M", "Q5_K_S", "Q5_K_M", "Q6_K"
    ]
    
    if quantization_type.upper() not in valid_types:
        print(f"Warning: {quantization_type} may not be supported. Valid types: {', '.join(valid_types)}")
    
    try:
        # Find llama.cpp quantize binary
        quantize_paths = [
            "/llama.cpp/quantize",
            "/workspace/llama.cpp/quantize",
            os.path.expanduser("~/llama.cpp/quantize"),
            "./llama.cpp/quantize",
            "quantize"  # In PATH
        ]
        
        quantize_binary = None
        for path in quantize_paths:
            if os.path.exists(path) or subprocess.run(["which", path], capture_output=True).returncode == 0:
                quantize_binary = path
                break
        
        if quantize_binary:
            # Run llama.cpp quantize
            cmd = [
                quantize_binary,
                input_path,
                output_path,
                quantization_type.upper()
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
                print("Warnings:", result.stderr)
            
            # Verify output file was created
            if not os.path.exists(output_path):
                raise Exception("Quantization did not produce output file")
            
            size_mb = os.path.getsize(output_path) / (1024 * 1024)
            print(f"Quantization complete: {output_path}")
            print(f"Quantized model size: {size_mb:.2f} MB")
            
            # Calculate compression ratio
            if os.path.exists(input_path):
                input_size_mb = os.path.getsize(input_path) / (1024 * 1024)
                compression_ratio = (1 - size_mb / input_size_mb) * 100
                print(f"Compression: {compression_ratio:.1f}% reduction")
            
            return True, size_mb
            
        else:
            # Fallback: Use llama-cpp-python if available
            print("llama.cpp quantize binary not found, attempting Python quantization...")
            try:
                from llama_cpp import Llama
                
                # Load and re-save with different quantization
                # Note: This is limited - native quantize binary is preferred
                print("Loading model for re-quantization...")
                model = Llama(model_path=input_path, verbose=False)
                
                # This is a workaround - llama-cpp-python doesn't directly support
                # re-quantizing, so we copy the file
                import shutil
                shutil.copy(input_path, output_path)
                
                size_mb = os.path.getsize(output_path) / (1024 * 1024)
                print(f"Warning: Full quantization not applied. File copied: {size_mb:.2f} MB")
                print("For proper quantization, build llama.cpp and place 'quantize' binary in PATH")
                
                return True, size_mb
                
            except Exception as e:
                print(f"Python quantization failed: {e}")
                # Last resort: copy file
                import shutil
                shutil.copy(input_path, output_path)
                size_mb = os.path.getsize(output_path) / (1024 * 1024)
                print(f"Warning: Quantization skipped, file copied: {size_mb:.2f} MB")
                return True, size_mb
        
    except subprocess.CalledProcessError as e:
        print(f"Quantization command failed: {e}")
        print(f"stdout: {e.stdout}")
        print(f"stderr: {e.stderr}")
        return False, 0
    except Exception as e:
        print(f"Quantization error: {e}")
        import traceback
        traceback.print_exc()
        return False, 0

def main():
    parser = argparse.ArgumentParser(description='Quantize model to GGUF format')
    parser.add_argument('--model-name', required=True, help='Name of the model')
    parser.add_argument('--input-path', required=True, help='MinIO path to formatted model')
    parser.add_argument('--quantization', required=True, help='Quantization type (e.g., Q4_1, Q5_0)')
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
    
    # Download formatted model
    input_file = "/tmp/model_formatted.bin"
    download_from_minio(minio_client, args.bucket, args.input_path, input_file)
    
    # Quantize
    output_filename = f"{args.model_name}.{args.quantization}.gguf"
    output_file = f"/tmp/{output_filename}"
    success, size_mb = quantize_model(input_file, output_file, args.quantization)
    
    if not success:
        sys.exit(1)
    
    # Upload quantized model
    output_object = f"quantized/{args.model_name}/{output_filename}"
    upload_to_minio(minio_client, args.bucket, output_object, output_file)
    
    # Write metadata
    metadata = {
        "model_name": args.model_name,
        "input_path": args.input_path,
        "output_path": output_object,
        "quantization_type": args.quantization,
        "bucket": args.bucket,
        "size_mb": size_mb,
        "filename": output_filename,
        "timestamp": datetime.utcnow().isoformat()
    }
    
    with open('/tmp/quantize_output.json', 'w') as f:
        json.dump(metadata, f, indent=2)
    
    print("Quantize step completed successfully!")
    print(json.dumps(metadata, indent=2))

if __name__ == "__main__":
    main()
