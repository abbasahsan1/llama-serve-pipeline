#!/usr/bin/env python3
"""
Fetch Step: Downloads model files and uploads them to MinIO
"""
import os
import sys
import requests
from minio import Minio
from minio.error import S3Error
from urllib.parse import urlparse
import argparse
import json
from datetime import datetime

def download_file(url, local_path):
    """Download a file from URL with progress tracking"""
    print(f"Downloading from {url}...")
    response = requests.get(url, stream=True)
    response.raise_for_status()
    
    total_size = int(response.headers.get('content-length', 0))
    block_size = 8192
    downloaded = 0
    
    with open(local_path, 'wb') as f:
        for chunk in response.iter_content(chunk_size=block_size):
            if chunk:
                f.write(chunk)
                downloaded += len(chunk)
                if total_size:
                    percent = (downloaded / total_size) * 100
                    print(f"Progress: {percent:.1f}%", end='\r')
    
    print(f"\nDownload complete: {local_path}")
    return local_path

def upload_to_minio(minio_client, bucket_name, object_name, file_path):
    """Upload file to MinIO bucket"""
    print(f"Uploading {file_path} to MinIO bucket '{bucket_name}' as '{object_name}'...")
    
    try:
        # Ensure bucket exists
        if not minio_client.bucket_exists(bucket_name):
            minio_client.make_bucket(bucket_name)
            print(f"Created bucket: {bucket_name}")
        
        # Upload file
        minio_client.fput_object(
            bucket_name,
            object_name,
            file_path,
        )
        print(f"Successfully uploaded to MinIO: {object_name}")
        return True
    except S3Error as e:
        print(f"Error uploading to MinIO: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description='Fetch model and upload to MinIO')
    parser.add_argument('--model-url', required=True, help='URL to download model from')
    parser.add_argument('--model-name', required=True, help='Name of the model')
    parser.add_argument('--minio-endpoint', default='my-minio.minio.svc.cluster.local:9000', help='MinIO endpoint')
    parser.add_argument('--minio-access-key', default='myaccesskey', help='MinIO access key')
    parser.add_argument('--minio-secret-key', default='mysecretkey', help='MinIO secret key')
    parser.add_argument('--bucket', default='models', help='MinIO bucket name')
    
    args = parser.parse_args()
    
    # Extract filename from URL
    parsed_url = urlparse(args.model_url)
    filename = os.path.basename(parsed_url.path) or f"{args.model_name}.bin"
    local_path = f"/tmp/{filename}"
    
    # Download model
    try:
        download_file(args.model_url, local_path)
    except Exception as e:
        print(f"Error downloading model: {e}")
        sys.exit(1)
    
    # Initialize MinIO client
    minio_client = Minio(
        args.minio_endpoint,
        access_key=args.minio_access_key,
        secret_key=args.minio_secret_key,
        secure=False
    )
    
    # Upload to MinIO
    object_name = f"raw/{args.model_name}/{filename}"
    success = upload_to_minio(minio_client, args.bucket, object_name, local_path)
    
    if not success:
        sys.exit(1)
    
    # Write metadata for next step
    metadata = {
        "model_name": args.model_name,
        "original_url": args.model_url,
        "minio_path": object_name,
        "bucket": args.bucket,
        "filename": filename,
        "timestamp": datetime.utcnow().isoformat()
    }
    
    with open('/tmp/fetch_output.json', 'w') as f:
        json.dump(metadata, f, indent=2)
    
    print("Fetch step completed successfully!")
    print(json.dumps(metadata, indent=2))

if __name__ == "__main__":
    main()
