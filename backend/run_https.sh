#!/bin/bash

# Run the FastAPI backend with HTTPS support

# Activate virtual environment
source .venv311/bin/activate

# Check if SSL certificates exist
if [ ! -f "cert.pem" ] || [ ! -f "key.pem" ]; then
    echo "SSL certificates not found. Generating self-signed certificate..."
    openssl req -x509 -newkey rsa:4096 -nodes -out cert.pem -keyout key.pem -days 365 -subj "/CN=localhost"
    echo "Certificate generated!"
fi

# Run uvicorn with SSL
echo "Starting server with HTTPS on https://localhost:8000"
uvicorn main:app --reload --host 0.0.0.0 --port 8000 --ssl-keyfile=./key.pem --ssl-certfile=./cert.pem
