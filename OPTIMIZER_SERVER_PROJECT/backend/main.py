import os
import sys
import logging
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Append parent directory to path to import services correctly
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.routes.jobs import router as jobs_router

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("backend.main")

app = FastAPI(
    title="Lecture Video Extractor API",
    description="FastAPI Backend for offline slide detection, OCR, PowerPoint, and PDF generation.",
    version="1.0.0"
)

# Enable CORS for all origins to ease frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8080", "http://127.0.0.1:8080", "http://localhost:8000", "*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include endpoint routes
app.include_router(jobs_router)

@app.get("/metrics")
def get_metrics():
    """Endpoint scraped by Prometheus to retrieve system performance and status metrics."""
    from services.metrics_service import update_metrics
    from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
    from fastapi import Response

    update_metrics()
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/")
def read_root():
    return {
        "status": "healthy",
        "service": "Lecture Extractor API Backend",
        "endpoints": {
            "create_job": "POST /jobs",
            "get_job": "GET /jobs/{job_id}",
            "get_job_status": "GET /jobs/{job_id}/status",
            "get_job_downloads": "GET /jobs/{job_id}/downloads",
            "delete_job": "DELETE /jobs/{job_id}",
            "metrics": "GET /metrics"
        }
    }

if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
