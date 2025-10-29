FROM python:3.11-slim

WORKDIR /app

# Install system dependencies for llama.cpp (optional, for production)
RUN apt-get update && apt-get install -y \
    build-essential \
    cmake \
    git \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# For production with actual llama.cpp:
# RUN git clone https://github.com/ggerganov/llama.cpp.git /llama.cpp && \
#     cd /llama.cpp && \
#     make && \
#     pip install llama-cpp-python

# Copy serve script
COPY serve.py .

EXPOSE 8000

CMD ["uvicorn", "serve:app", "--host", "0.0.0.0", "--port", "8000"]
