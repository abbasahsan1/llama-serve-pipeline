FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    git \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
RUN pip install --no-cache-dir \
    minio \
    numpy

# Copy format script
COPY format.py /app/format.py

RUN chmod +x /app/format.py

# Note: In production, you'd clone and build llama.cpp here
# RUN git clone https://github.com/ggerganov/llama.cpp.git /llama.cpp
# WORKDIR /llama.cpp
# RUN make

WORKDIR /app

ENTRYPOINT ["python", "/app/format.py"]
