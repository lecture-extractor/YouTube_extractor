#!/bin/bash
set -e

echo "🚀 Starting Lecture Extractor Deployment..."

# Ensure we are in the correct directory
cd "$(dirname "$0")"

# Check if Docker is installed
if ! command -v docker &> /dev/null; then
    echo "❌ Error: Docker is not installed or not in PATH."
    exit 1
fi

# Build and deploy the services
echo "📦 Building and starting Docker containers..."
docker compose up -d --build

# Wait for services to start
echo "⏳ Waiting for services to initialize..."
sleep 5

# Check status of containers
echo "📊 Container Status:"
docker compose ps

echo "✅ Deployment script completed!"
echo "🌐 Access the application at: http://<EC2-PUBLIC-IP>/"
echo "🩺 API Health Check at: http://<EC2-PUBLIC-IP>/api/health"
