"""
FastAPI route handlers for job management.

All job state is stored in Redis via JobManager. Background processing
is dispatched to Celery workers. No thread-based orchestration is used.
"""

import os
import sys
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
import asyncio

# Ensure project root is importable
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.models.job import JobCreate, JobDetail, JobStatus
from services.job_manager import JobManager, get_redis
from services.queue_manager import QueueMonitor

logger = logging.getLogger("backend.jobs")

router = APIRouter(prefix="/jobs", tags=["jobs"])

# Shared instances
_job_manager = JobManager(output_base_dir="outputs")
_queue_monitor = QueueMonitor()


# ==========================================
# ENDPOINT IMPLEMENTATIONS
# ==========================================

@router.post("", response_model=JobDetail, status_code=201)
def create_job(payload: JobCreate):
    """Create a new extraction job and dispatch it to a Celery worker."""
    params = {
        "interval": payload.interval,
        "sensitivity": payload.sensitivity,
        "webcam_regions": payload.webcam_regions,
        "ignore_bottom": payload.ignore_bottom,
        "ignore_top": payload.ignore_top,
        "persistence_frames": payload.persistence_frames,
        "ocr": payload.ocr,
        "ppt": payload.ppt,
        "pdf": payload.pdf,
    }

    job = _job_manager.create_job(payload.video_path_or_url, params)
    return job


@router.get("", response_model=list)
def list_jobs():
    """List all jobs (most recent first)."""
    return _job_manager.list_jobs()


@router.get("/{job_id}", response_model=JobDetail)
def get_job(job_id: str):
    """Retrieve detailed job information."""
    job = _job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/{job_id}/status", response_model=JobStatus)
def get_job_status(job_id: str):
    """Retrieve real-time status metrics for a job."""
    status = _job_manager.get_job_status(job_id)
    if not status:
        raise HTTPException(status_code=404, detail="Job not found")
    return status


@router.websocket("/{job_id}/ws")
async def websocket_job_status(websocket: WebSocket, job_id: str):
    """
    Real-time WebSocket endpoint that streams job progress via Redis Pub/Sub.
    """
    await websocket.accept()
    
    status = _job_manager.get_job_status(job_id)
    if not status:
        await websocket.close(code=1008, reason="Job not found")
        return
        
    # Send the initial status immediately
    await websocket.send_json(status)
        
    r = get_redis()
    pubsub = r.pubsub()
    channel_name = f"job_updates:{job_id}"
    pubsub.subscribe(channel_name)
    
    try:
        while True:
            message = pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message and message["type"] == "message":
                data = message["data"]
                if isinstance(data, bytes):
                    data = data.decode("utf-8")
                await websocket.send_text(data)
                
                import json
                parsed = json.loads(data)
                if parsed.get("status") in ["completed", "failed", "cancelled"]:
                    break
                    
            await asyncio.sleep(0.05)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"WebSocket error for job {job_id}: {e}")
    finally:
        pubsub.unsubscribe(channel_name)
        pubsub.close()
        
        try:
            await websocket.close()
        except:
            pass


@router.get("/{job_id}/downloads")
def get_job_downloads(
    job_id: str,
    format: Optional[str] = Query(None, description="Download format: pdf or pptx"),
):
    """Download job output files (PPTX or PDF)."""
    job = _job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    from fastapi.responses import RedirectResponse
    from services.storage_service import StorageService

    storage = StorageService()
    pptx_key = f"jobs/{job_id}/lecture_presentation.pptx"
    pdf_key = f"jobs/{job_id}/lecture_presentation.pdf"

    local_output_dir = os.path.join(_job_manager.output_base_dir, job_id)
    local_pptx = os.path.join(local_output_dir, "lecture_presentation.pptx")
    local_pdf = os.path.join(local_output_dir, "lecture_presentation.pdf")

    # No format specified → return catalog of available files
    if format is None:
        files = {}
        if storage.exists(pptx_key) or os.path.exists(local_pptx):
            files["pptx"] = f"/jobs/{job_id}/downloads?format=pptx"
        if storage.exists(pdf_key) or os.path.exists(local_pdf):
            files["pdf"] = f"/jobs/{job_id}/downloads?format=pdf"
        return {"job_id": job_id, "status": job["status"], "downloads": files}

    if format.lower() == "pptx":
        if storage.exists(pptx_key):
            url = storage.generate_presigned_url(pptx_key)
            if url:
                return RedirectResponse(url=url, status_code=307)
        if os.path.exists(local_pptx):
            return FileResponse(local_pptx, filename="lecture_presentation.pptx")
        raise HTTPException(status_code=404, detail="PowerPoint file not found or still generating")

    if format.lower() == "pdf":
        if storage.exists(pdf_key):
            url = storage.generate_presigned_url(pdf_key)
            if url:
                return RedirectResponse(url=url, status_code=307)
        if os.path.exists(local_pdf):
            return FileResponse(local_pdf, filename="lecture_presentation.pdf")
        raise HTTPException(status_code=404, detail="PDF file not found or still generating")

    raise HTTPException(status_code=400, detail="Invalid format parameter. Choose 'pdf' or 'pptx'")


@router.delete("/{job_id}")
def delete_job(job_id: str):
    """Cancel a running job (if active), delete all outputs, and remove from Redis."""
    job = _job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    success = _job_manager.delete_job(job_id)
    if success:
        return {"job_id": job_id, "detail": "Job successfully cancelled and deleted"}
    raise HTTPException(status_code=500, detail="Failed to delete job")


# ==========================================
# QUEUE MONITORING ENDPOINT
# ==========================================

@router.get("/queue/status")
def get_queue_status():
    """Returns a summary of the Celery worker queue health."""
    return _queue_monitor.get_queue_summary()
