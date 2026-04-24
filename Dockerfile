# Elephant Movement Ecology - Docker Image
# Production-ready container for analysis pipeline

FROM python:3.11-slim

LABEL maintainer="Elephant Conservation Team <conservation@bhutan.gov.bt>"
LABEL description="Asian elephant movement ecology and human-wildlife conflict analysis in Bhutan"
LABEL version="1.0.0"

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gdal-bin \
    libgdal-dev \
    libgeos-dev \
    libproj-dev \
    libffi-dev \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Set GDAL environment
ENV CPLUS_INCLUDE_PATH=/usr/include/gdal
ENV C_INCLUDE_PATH=/usr/include/gdal

# Create non-root user
RUN useradd --create-home --shell /bin/bash elephant

WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY 06_analysis/ ./06_analysis/
COPY 02_data/ ./02_data/
COPY run_pipeline.py .

# Create output directories
RUN mkdir -p 02_data/processed_data \
    04_outputs/python/figures \
    04_outputs/python/models \
    04_outputs/python/reports \
    04_outputs/python/error_logs \
    04_outputs/python/interactive_maps \
    04_outputs/python/pipeline_state \
    04_outputs/r/runs \
    04_outputs/r/reports

# Change ownership to non-root user
RUN chown -R elephant:elephant /app
USER elephant

# Set Python path
ENV PYTHONPATH=/app:/app/06_analysis

# Default command
CMD ["python", "run_pipeline.py"]

# Health check
HEALTHCHECK --interval=30s --timeout=30s --start-period=5s --retries=3 \
    CMD python -c "import sys; sys.exit(0)" || exit 1
