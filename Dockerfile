FROM python:3.9-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy environment file
COPY .env .

# Copy application code
COPY server.py .
COPY static/ static/

# Create images directory
RUN mkdir -p static/images

# Expose port
EXPOSE 8001

# Start the application with environment variable logging
CMD sh -c 'echo "=== Environment Variables ===" && \
    env | grep -E "^(MONGO_URL|DB_NAME|JWT_SECRET|JWT_ALGORITHM|BACKEND_URL|CLAUDE_API_KEY|STABILITY_API_KEY)=" && \
    echo "=== Starting Application ===" && \
    uvicorn server:app --host 0.0.0.0 --port 8001'
