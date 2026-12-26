from pydantic import BaseModel, Field
from typing import List, Optional

class JobCreate(BaseModel):
    video_path_or_url: str = Field(..., description="Local path to MP4 or YouTube URL")
    interval: Optional[float] = Field(None, description="Sampling interval in seconds. If None, auto-calculated.")
    sensitivity: str = Field("medium", description="Sensitivity level: low, medium, or high")
    webcam_regions: Optional[List[List[float]]] = Field(None, description="List of ignore boxes: [ymin, xmin, ymax, xmax] (normalized 0.0 - 1.0)")
    ignore_bottom: float = Field(0.08, description="Percentage of bottom screen to ignore")
    ignore_top: float = Field(0.0, description="Percentage of top screen to ignore")
    persistence_frames: int = Field(1, description="Number of consecutive frames a change must remain stable")
    ocr: bool = Field(True, description="Whether to run post-hoc parallel OCR")
    ppt: bool = Field(True, description="Whether to generate PPT presentation")
    pdf: bool = Field(True, description="Whether to convert presentation to PDF")

class JobStatus(BaseModel):
    job_id: Optional[str] = None
    status: Optional[str] = None
    slides_found: int = 0
    speed: float = 0.0
    eta: str = "--:--:--"
    progress: float = 0.0
    current_step: int = 0
    current_step_name: str = "pending"
    error_message: Optional[str] = None

class JobDetail(BaseModel):
    job_id: str
    status: str  # pending, running, completed, failed, cancelled
    video_path_or_url: str
    output_dir: str
    created_at: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    status_metrics: JobStatus
    error_message: Optional[str] = None
