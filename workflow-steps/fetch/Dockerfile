FROM python:3.11-slim

WORKDIR /app

# Install dependencies
RUN pip install --no-cache-dir \
    requests \
    minio

# Copy fetch script
COPY fetch.py /app/fetch.py

RUN chmod +x /app/fetch.py

ENTRYPOINT ["python", "/app/fetch.py"]
