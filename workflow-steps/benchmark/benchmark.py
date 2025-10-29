#!/usr/bin/env python3
"""
Benchmark Step: Evaluates quantized model performance and stores results in PostgreSQL
Uses llama-cpp-python for real benchmarking
"""
import os
import sys
import json
import argparse
import time
import psycopg2
from minio import Minio
from datetime import datetime

def download_from_minio(minio_client, bucket, object_name, local_path):
    """Download file from MinIO"""
    print(f"Downloading {object_name} from MinIO...")
    minio_client.fget_object(bucket, object_name, local_path)
    print(f"Downloaded to {local_path}")

def run_benchmark(model_path, model_name, quantization_type):
    """
    Run performance benchmarks on the quantized model using llama-cpp-python
    Metrics: load time, inference speed, memory usage, perplexity
    """
    print(f"Running benchmarks on {model_path}...")
    
    results = {
        "model_name": model_name,
        "quantization_type": quantization_type,
        "model_path": model_path,
        "timestamp": datetime.utcnow().isoformat(),
    }
    
    try:
        from llama_cpp import Llama
        import psutil
        import resource
        
        model_size = os.path.getsize(model_path) / (1024 * 1024)  # MB
        results["model_size_mb"] = round(model_size, 2)
        
        # Measure load time
        print("Loading model...")
        load_start = time.time()
        process = psutil.Process()
        mem_before = process.memory_info().rss / (1024 * 1024)  # MB
        
        model = Llama(
            model_path=model_path,
            n_ctx=2048,
            n_threads=4,
            n_batch=512,
            verbose=False
        )
        
        load_time = time.time() - load_start
        mem_after = process.memory_info().rss / (1024 * 1024)  # MB
        memory_usage = mem_after - mem_before
        
        results["load_time_sec"] = round(load_time, 2)
        results["memory_usage_mb"] = round(memory_usage, 2)
        
        # Measure inference speed
        print("Running inference benchmark...")
        test_prompt = "Once upon a time in a land far away"
        
        inference_start = time.time()
        output = model(
            test_prompt,
            max_tokens=128,
            temperature=0.8,
            top_p=0.95,
            echo=False
        )
        inference_time = time.time() - inference_start
        
        # Calculate tokens per second
        generated_text = output['choices'][0]['text']
        token_count = output['usage']['completion_tokens']
        tokens_per_second = token_count / inference_time if inference_time > 0 else 0
        
        results["tokens_per_second"] = round(tokens_per_second, 2)
        results["tokens_generated"] = token_count
        results["inference_time_sec"] = round(inference_time, 2)
        
        # Run perplexity test with a longer sample
        print("Calculating perplexity...")
        perplexity_text = """The quick brown fox jumps over the lazy dog. 
        This is a test sentence for calculating model perplexity. 
        The model should predict these tokens with reasonable accuracy."""
        
        try:
            perp_result = model(
                perplexity_text,
                max_tokens=0,
                logprobs=1,
                echo=True
            )
            
            # Calculate perplexity from log probabilities
            if 'choices' in perp_result and len(perp_result['choices']) > 0:
                logprobs = perp_result['choices'][0].get('logprobs', {}).get('token_logprobs', [])
                if logprobs:
                    # Filter out None values
                    valid_logprobs = [lp for lp in logprobs if lp is not None]
                    if valid_logprobs:
                        avg_logprob = sum(valid_logprobs) / len(valid_logprobs)
                        perplexity = 2 ** (-avg_logprob)
                        results["perplexity"] = round(perplexity, 2)
                    else:
                        results["perplexity"] = None
                else:
                    results["perplexity"] = None
            else:
                results["perplexity"] = None
        except Exception as e:
            print(f"Perplexity calculation failed: {e}")
            results["perplexity"] = None
        
        results["status"] = "success"
        
        print(f"\nBenchmark Results:")
        print(f"  Model Size: {results['model_size_mb']} MB")
        print(f"  Load Time: {results['load_time_sec']} seconds")
        print(f"  Memory Usage: {results['memory_usage_mb']} MB")
        print(f"  Tokens/Second: {results['tokens_per_second']}")
        print(f"  Perplexity: {results.get('perplexity', 'N/A')}")
        
        return results
        
    except Exception as e:
        print(f"Benchmark error: {e}")
        import traceback
        traceback.print_exc()
        results.update({
            "status": "failed",
            "error": str(e)
        })
        return results

def store_results_in_postgres(results, pg_config):
    """Store benchmark results in PostgreSQL"""
    print("Storing results in PostgreSQL...")
    
    try:
        conn = psycopg2.connect(
            host=pg_config['host'],
            port=pg_config['port'],
            database=pg_config['database'],
            user=pg_config['user'],
            password=pg_config['password']
        )
        cursor = conn.cursor()
        
        # Create table if not exists
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS model_benchmarks (
                id SERIAL PRIMARY KEY,
                model_name VARCHAR(255),
                quantization_type VARCHAR(50),
                model_path TEXT,
                model_size_mb FLOAT,
                load_time_sec FLOAT,
                tokens_per_second FLOAT,
                memory_usage_mb FLOAT,
                perplexity FLOAT,
                status VARCHAR(50),
                timestamp TIMESTAMP,
                error TEXT
            )
        """)
        
        # Insert benchmark results
        cursor.execute("""
            INSERT INTO model_benchmarks 
            (model_name, quantization_type, model_path, model_size_mb, 
             load_time_sec, tokens_per_second, memory_usage_mb, perplexity, 
             status, timestamp, error)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            results['model_name'],
            results['quantization_type'],
            results['model_path'],
            results.get('model_size_mb'),
            results.get('load_time_sec'),
            results.get('tokens_per_second'),
            results.get('memory_usage_mb'),
            results.get('perplexity'),
            results['status'],
            results['timestamp'],
            results.get('error')
        ))
        
        conn.commit()
        cursor.close()
        conn.close()
        
        print("Results stored successfully in PostgreSQL")
        return True
    except Exception as e:
        print(f"PostgreSQL error: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description='Benchmark quantized model')
    parser.add_argument('--model-name', required=True)
    parser.add_argument('--model-path', required=True, help='MinIO path to quantized model')
    parser.add_argument('--quantization', required=True)
    parser.add_argument('--minio-endpoint', default='my-minio.minio.svc.cluster.local:9000')
    parser.add_argument('--minio-access-key', default='myaccesskey')
    parser.add_argument('--minio-secret-key', default='mysecretkey')
    parser.add_argument('--bucket', default='models')
    parser.add_argument('--pg-host', default='postgres.default.svc.cluster.local')
    parser.add_argument('--pg-port', default='5432')
    parser.add_argument('--pg-database', default='ml_pipeline')
    parser.add_argument('--pg-user', default='postgres')
    parser.add_argument('--pg-password', default='postgres')
    
    args = parser.parse_args()
    
    # Initialize MinIO
    minio_client = Minio(
        args.minio_endpoint,
        access_key=args.minio_access_key,
        secret_key=args.minio_secret_key,
        secure=False
    )
    
    # Download quantized model
    model_file = "/tmp/model_quantized.gguf"
    download_from_minio(minio_client, args.bucket, args.model_path, model_file)
    
    # Run benchmarks
    results = run_benchmark(model_file, args.model_name, args.quantization)
    
    # Store in PostgreSQL
    pg_config = {
        'host': args.pg_host,
        'port': args.pg_port,
        'database': args.pg_database,
        'user': args.pg_user,
        'password': args.pg_password
    }
    
    success = store_results_in_postgres(results, pg_config)
    
    # Write output metadata
    with open('/tmp/benchmark_output.json', 'w') as f:
        json.dump(results, f, indent=2)
    
    if not success or results['status'] != 'success':
        sys.exit(1)
    
    print("Benchmark step completed successfully!")
    print(json.dumps(results, indent=2))

if __name__ == "__main__":
    main()
