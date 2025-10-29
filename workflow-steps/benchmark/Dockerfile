FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
RUN pip install --no-cache-dir \
    minio \
    psycopg2-binary

# Copy benchmark script
COPY benchmark.py /app/benchmark.py

RUN chmod +x /app/benchmark.py

ENTRYPOINT ["python", "/app/benchmark.py"]
