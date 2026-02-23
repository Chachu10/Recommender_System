# Dockerfile for Movie Recommendation Inference Service
# Supports zero-downtime deployments with versioning

FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY serve.py /app/
COPY models/matrix_factorization /app/models/matrix_factorization
COPY models/hybrid /app/models/hybrid
COPY pipeline /app/pipeline

# Create necessary directories
RUN mkdir -p /app/data/collected /app/models /app/reports

# Expose the service port
EXPOSE 8082

# Health check (using curl which is more reliable in containers)
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8082/health', timeout=5)" || exit 1

# Run with gunicorn for production

RUN pip install --no-cache-dir flask gunicorn prometheus_client

# Use environment variables for configuration
CMD ["gunicorn", "--bind", "0.0.0.0:8082", "--workers", "2", "--timeout", "60", "--access-logfile", "-", "--error-logfile", "-", "serve:app"]

