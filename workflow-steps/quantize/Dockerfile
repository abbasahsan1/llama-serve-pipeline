FROM python:3.11-slim

WORKDIR /app

# Install system dependencies for building llama.cpp
RUN apt-get update && apt-get install -y \
    git \
    build-essential \
    cmake \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
RUN pip install --no-cache-dir minio

# Copy quantize script
COPY quantize.py /app/quantize.py

RUN chmod +x /app/quantize.py

# Note: In production, clone and build llama.cpp quantize tool
# RUN git clone https://github.com/ggerganov/llama.cpp.git /llama.cpp && \
#     cd /llama.cpp && \
#     make quantize

ENTRYPOINT ["python", "/app/quantize.py"]
