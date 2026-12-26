"""
Celery task definitions for the lecture content extraction pipeline.

This module defines the main extraction task which runs inside a Celery
worker process. It reuses all existing services (FrameExtractor, SlideDetector,
ChangeClassifier, OCRService, PPTGenerator, PDFGenerator) without modifying them.

Features:
  - Automatic retry on transient failures (up to 3 retries with exponential backoff)
  - Real-time progress updates pushed to Redis via JobManager
  - Graceful failure handling with detailed error recording
  - Crash-safe via task_acks_late + task_reject_on_worker_lost
"""

import os
import sys
import json
import time
import logging
import traceback
from datetime import datetime

import cv2

# Ensure project root is on the path so services can be imported
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from services.queue_manager import celery_app
from services.job_manager import JobManager
from services.frame_extractor import FrameExtractor
from services.slide_detector import SlideDetector
from services.change_classifier import ChangeClassifier
from services.ocr_service import OCRService
from services.ppt_generator import PPTGenerator
from services.pdf_generator import PDFGenerator
from services.youtube_stream import YouTubeStreamResolver, YouTubeExtractionError
from services.parallel_preprocessor import ParallelFramePreprocessor

logger = logging.getLogger("workers.tasks")


def format_seconds(seconds: float) -> str:
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


@celery_app.task(
    bind=True,
    name="workers.tasks.run_extraction_task",
    max_retries=3,
    default_retry_delay=10,
    acks_late=True,
    reject_on_worker_lost=True,
    track_started=True,
)
def run_extraction_task(self, job_id: str, video_path_or_url: str, params: dict):
    """
    Main Celery task executing the full lecture extraction pipeline.

    Stages:
      1. Video resolution & frame streaming
      2. Slide detection & content filtering (visual-only)
      3. Post-hoc parallel OCR & PPT generation
      4. PDF export via LibreOffice

    Progress is pushed to Redis after every batch of processed frames
    and at each stage transition.
    """
    logger.info(f"[Task {self.request.id}] Starting pipeline for job {job_id}")
    pipeline_start_time = time.time()

    # Mark job as running
    JobManager.update_progress(
        job_id,
        status="running",
        started_at=datetime.now().isoformat(),
        current_step=1,
        current_step_name="Slide Detection & Content Filtering",
    )

    # Resolve output paths
    job_data = JobManager(output_base_dir="outputs").get_job(job_id)
    if not job_data:
        logger.error(f"Job {job_id} not found in Redis")
        return {"status": "failed", "error": "Job record not found"}

    output_dir = job_data["output_dir"]
    slides_dir = os.path.join(output_dir, "slides")
    metadata_path = os.path.join(output_dir, "slide_metadata.json")
    video_metadata_path = os.path.join(output_dir, "video_metadata.json")
    ocr_results_path = os.path.join(output_dir, "ocr_results.json")
    ocr_summary_path = os.path.join(output_dir, "ocr_summary.json")
    pptx_path = os.path.join(output_dir, "lecture_presentation.pptx")
    pdf_path = os.path.join(output_dir, "lecture_presentation.pdf")

    cleanup_fn = lambda: None

    try:
        os.makedirs(slides_dir, exist_ok=True)

        # ====================================================
        # STAGE 1: Video Resolution & Frame Streaming
        # ====================================================
        if YouTubeStreamResolver.is_youtube_url(video_path_or_url):
            logger.info(f"Job {job_id}: Resolving YouTube stream...")
            def update_task_progress(msg: str):
                JobManager.update_progress(
                    job_id,
                    status="running",
                    current_step=1,
                    current_step_name=msg,
                )
            try:
                metadata, frame_generator, cleanup_fn = YouTubeStreamResolver.process_youtube_video(
                    video_path_or_url, interval=params.get("interval"), progress_callback=update_task_progress
                )
            except YouTubeExtractionError as exc:
                # Permanent errors that should NOT be retried
                permanent_codes = {
                    "VIDEO_PRIVATE", "AUTH_REQUIRED", "AUTH_EXPIRED", 
                    "VIDEO_UNAVAILABLE", "BOT_VERIFICATION", 
                    "GEO_RESTRICTED", "MEMBERS_ONLY"
                }
                if exc.code in permanent_codes:
                    logger.error(f"Job {job_id}: Permanent YouTube error {exc.code}, aborting extraction.")
                    # Let it fall through to the outer except Exception block which handles failure without retrying
                    raise exc
                else:
                    logger.warning(f"Job {job_id}: Transient YouTube error {exc.code}, retrying: {exc.message}")
                    raise self.retry(exc=exc)
            except Exception as exc:
                logger.warning(f"Job {job_id}: YouTube resolution failed with unexpected error, retrying: {exc}")
                raise self.retry(exc=exc)
        else:
            abs_video = os.path.abspath(video_path_or_url)
            if not os.path.exists(abs_video):
                raise FileNotFoundError(f"Local video file not found: {abs_video}")

            extractor = FrameExtractor(abs_video, extraction_interval=params.get("interval"))
            extractor.validate_video()
            metadata = extractor.get_metadata()
            frame_generator = extractor.extract_frames()

        # Save video metadata
        with open(video_metadata_path, "w", encoding="utf-8") as f:
            json.dump({
                "title": getattr(metadata, "title", "Lecture Video"),
                "video_path": metadata.video_path,
                "duration": metadata.duration_seconds,
                "width": metadata.width,
                "height": metadata.height,
                "fps": metadata.fps,
                "total_frames": metadata.total_frames,
            }, f, indent=4)

        # Initialize detector and classifier
        webcam_boxes = [tuple(r) for r in (params.get("webcam_regions") or [])]
        detector = SlideDetector(
            sensitivity=params.get("sensitivity", "medium"),
            ignore_regions=webcam_boxes,
            ignore_bottom_ratio=params.get("ignore_bottom", 0.08),
            ignore_top_ratio=params.get("ignore_top", 0.0),
        )
        classifier = ChangeClassifier()

        # Calculate candidate step
        resolved_interval = params.get("interval")
        if resolved_interval is None:
            duration = metadata.duration_seconds or 0.0
            if duration <= 600:
                resolved_interval = 2.0
            elif duration <= 1800:
                resolved_interval = 3.0
            elif duration <= 3600:
                resolved_interval = 4.0
            else:
                resolved_interval = 5.0

        fps = metadata.fps if (metadata.fps and metadata.fps > 0) else 30.0
        candidate_step = max(1, int(round(fps * resolved_interval)))
        total_frames = (
            metadata.total_frames
            if (metadata.total_frames and metadata.total_frames > 0)
            else int((metadata.duration_seconds or 0.0) * fps)
        )
        total_candidates = max(1, int(total_frames / candidate_step))

        # ====================================================
        # STAGE 2: Slide Detection Loop
        # ====================================================
        preprocessor = ParallelFramePreprocessor(frame_generator, detector)
        preprocessed_gen = preprocessor.get_preprocessed_frames()

        processed_candidates = 0
        unique_content_count = 0
        slide_id = 0
        slide_metadata_list = []

        prev_accepted_frame = None
        prev_accepted_gray = None
        prev_accepted_hash = None
        prev_accepted_edge = None

        candidate_frame = None
        candidate_gray = None
        candidate_hash = None
        candidate_edge = None
        candidate_timestamp = None
        stable_count = 0
        persistence_threshold = params.get("persistence_frames", 1)

        loop_start_time = time.time()

        for precomputed in preprocessed_gen:
            frame_idx = precomputed["frame_idx"]
            timestamp_seconds = precomputed["timestamp_seconds"]
            current_frame = precomputed["frame"]
            gray_curr = precomputed["gray"]
            face_boxes = precomputed["face_boxes"]
            is_presenter = precomputed["is_presenter"]
            dhash_curr = precomputed["dhash"]
            edge_curr = precomputed["edge_mask"]

            processed_candidates += 1
            timestamp_str = format_seconds(timestamp_seconds)

            # Skip presenter-only frames
            if is_presenter:
                candidate_frame = None
                candidate_gray = None
                candidate_hash = None
                candidate_edge = None
                stable_count = 0

                if processed_candidates % 10 == 0:
                    elapsed = max(0.001, time.time() - loop_start_time)
                    avg_speed = processed_candidates / elapsed
                    progress = min(100.0, (processed_candidates / total_candidates) * 100.0)
                    remaining = max(0, total_candidates - processed_candidates)
                    eta_sec = remaining / avg_speed if avg_speed > 0 else 0
                    eta_str = format_seconds(eta_sec) if eta_sec > 0 else "--:--:--"

                    JobManager.update_progress(
                        job_id,
                        slides_found=unique_content_count,
                        speed=avg_speed,
                        eta=eta_str,
                        progress=progress,
                    )
                continue

            # Baseline slide
            if prev_accepted_frame is None:
                slide_id += 1
                unique_content_count += 1
                slide_filename = f"slide_{slide_id:04d}.jpg"
                cv2.imwrite(os.path.join(slides_dir, slide_filename), current_frame)

                slide_metadata_list.append({
                    "slide_id": slide_id,
                    "timestamp": timestamp_str,
                    "change_type": "new_slide",
                    "file": f"slides/{slide_filename}",
                })

                prev_accepted_frame = current_frame.copy()
                prev_accepted_gray = gray_curr
                prev_accepted_hash = dhash_curr
                prev_accepted_edge = edge_curr
                continue

            # Evaluate visual change
            is_significant, score, details = detector.analyze_change_precomputed(
                gray_curr, dhash_curr, edge_curr, face_boxes,
                prev_accepted_gray, prev_accepted_hash, prev_accepted_edge,
                sensitive=True,
            )

            if is_significant:
                if candidate_frame is None:
                    candidate_frame = current_frame.copy()
                    candidate_gray = gray_curr
                    candidate_hash = dhash_curr
                    candidate_edge = edge_curr
                    candidate_timestamp = timestamp_str
                    stable_count = 0
                else:
                    is_cand_diff, _, _ = detector.analyze_change_precomputed(
                        gray_curr, dhash_curr, edge_curr, face_boxes,
                        candidate_gray, candidate_hash, candidate_edge,
                        sensitive=False,
                    )
                    if not is_cand_diff:
                        stable_count += 1
                        if stable_count >= persistence_threshold:
                            slide_id += 1
                            unique_content_count += 1
                            slide_filename = f"slide_{slide_id:04d}.jpg"
                            cv2.imwrite(os.path.join(slides_dir, slide_filename), candidate_frame)

                            change_type = classifier.classify(candidate_frame, prev_accepted_frame, details)
                            slide_metadata_list.append({
                                "slide_id": slide_id,
                                "timestamp": candidate_timestamp,
                                "change_type": change_type,
                                "file": f"slides/{slide_filename}",
                            })

                            prev_accepted_frame = candidate_frame.copy()
                            prev_accepted_gray = candidate_gray
                            prev_accepted_hash = candidate_hash
                            prev_accepted_edge = candidate_edge

                            candidate_frame = None
                            candidate_gray = None
                            candidate_hash = None
                            candidate_edge = None
                            candidate_timestamp = None
                            stable_count = 0
                    else:
                        candidate_frame = current_frame.copy()
                        candidate_gray = gray_curr
                        candidate_hash = dhash_curr
                        candidate_edge = edge_curr
                        candidate_timestamp = timestamp_str
                        stable_count = 0
            else:
                if candidate_frame is not None:
                    candidate_frame = None
                    candidate_gray = None
                    candidate_hash = None
                    candidate_edge = None
                    candidate_timestamp = None
                    stable_count = 0

            # Periodic progress update
            if processed_candidates % 10 == 0 or processed_candidates == total_candidates:
                elapsed = max(0.001, time.time() - loop_start_time)
                avg_speed = processed_candidates / elapsed
                progress = min(100.0, (processed_candidates / total_candidates) * 100.0)
                remaining = max(0, total_candidates - processed_candidates)
                eta_sec = remaining / avg_speed if avg_speed > 0 else 0
                eta_str = format_seconds(eta_sec) if eta_sec > 0 else "--:--:--"

                JobManager.update_progress(
                    job_id,
                    slides_found=unique_content_count,
                    speed=avg_speed,
                    eta=eta_str,
                    progress=progress,
                )

        # Clean up video resources
        cleanup_fn()

        # Save slide metadata
        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(slide_metadata_list, f, indent=4)

        logger.info(f"Job {job_id}: Visual detection complete — {unique_content_count} slides captured")

        # ====================================================
        # STAGE 3: Post-Hoc OCR & PPT Generation
        # ====================================================
        ocr_duration = None
        ppt_duration = None
        if params.get("ocr", True) or params.get("ppt", True):
            JobManager.update_progress(
                job_id,
                current_step=2,
                current_step_name="Post-Hoc OCR & PPT Generation",
                progress=0.0,
            )

            if params.get("ocr", True):
                ocr_start_time = time.time()
                ocr_service = OCRService()
                ocr_service.process_slides_parallel(
                    slides_dir=slides_dir,
                    metadata_path=metadata_path,
                    output_results_path=ocr_results_path,
                    output_summary_path=ocr_summary_path,
                )
                ocr_duration = time.time() - ocr_start_time
                logger.info(f"Job {job_id}: OCR processing complete in {ocr_duration:.2f}s")

            if params.get("ppt", True):
                ppt_start_time = time.time()
                ppt_gen = PPTGenerator(output_dir=output_dir)
                ppt_gen.generate()
                ppt_duration = time.time() - ppt_start_time
                logger.info(f"Job {job_id}: PPT generation complete in {ppt_duration:.2f}s")

        # ====================================================
        # STAGE 4: PDF Export
        # ====================================================
        pdf_duration = None
        if params.get("pdf", True):
            JobManager.update_progress(
                job_id,
                current_step=3,
                current_step_name="PDF Export (LibreOffice)",
                progress=0.0,
            )

            pdf_start_time = time.time()
            pdf_gen = PDFGenerator(output_dir=output_dir)
            pdf_gen.convert(pptx_path, pdf_path)
            pdf_duration = time.time() - pdf_start_time
            logger.info(f"Job {job_id}: PDF export complete in {pdf_duration:.2f}s")

        # ====================================================
        # STAGE 5: Upload outputs to Cloudflare R2 & Cleanup
        # ====================================================
        JobManager.update_progress(
            job_id,
            current_step=4,
            current_step_name="Uploading outputs to Cloudflare R2",
            progress=0.0,
        )

        try:
            from services.storage_service import StorageService
            storage = StorageService()

            # 1. Upload slides
            if os.path.exists(slides_dir):
                slide_files = [f for f in os.listdir(slides_dir) if f.endswith((".jpg", ".jpeg", ".png"))]
                total_slides = len(slide_files)
                for idx, sfile in enumerate(slide_files):
                    local_spath = os.path.join(slides_dir, sfile)
                    r2_skey = f"jobs/{job_id}/slides/{sfile}"
                    storage.upload_file(local_spath, r2_skey)
                    # Update progress (0.0 to 70.0%) during slide upload
                    pct = ((idx + 1) / max(1, total_slides)) * 70.0
                    JobManager.update_progress(job_id, progress=pct)

            # 2. Upload metadata JSON files
            json_files = {
                "slide_metadata.json": metadata_path,
                "video_metadata.json": video_metadata_path,
                "ocr_results.json": ocr_results_path,
                "ocr_summary.json": ocr_summary_path
            }
            for name, path in json_files.items():
                if os.path.exists(path):
                    storage.upload_file(path, f"jobs/{job_id}/{name}")

            # 3. Upload PPTX
            if os.path.exists(pptx_path):
                storage.upload_file(pptx_path, f"jobs/{job_id}/lecture_presentation.pptx")

            # 4. Upload PDF
            if os.path.exists(pdf_path):
                storage.upload_file(pdf_path, f"jobs/{job_id}/lecture_presentation.pdf")

            if storage.is_configured:
                logger.info(f"Job {job_id}: Successfully uploaded all outputs to Cloudflare R2")
                # Clean up local temporary output directory
                import shutil
                shutil.rmtree(output_dir, ignore_errors=True)
                logger.info(f"Job {job_id}: Cleaned up local temporary output directory {output_dir}")
            else:
                logger.info(f"Job {job_id}: Cloudflare R2 is not configured. Retaining local files in outputs/ directory.")

        except Exception as se:
            logger.error(f"Job {job_id}: R2 storage upload failed: {se}")

        # ====================================================
        # DONE
        # ====================================================
        total_duration = time.time() - pipeline_start_time
        JobManager.update_progress(
            job_id,
            status="completed",
            completed_at=datetime.now().isoformat(),
            progress=100.0,
            current_step_name="Pipeline completed successfully",
            ocr_duration_seconds=ocr_duration,
            ppt_duration_seconds=ppt_duration,
            pdf_duration_seconds=pdf_duration,
            total_duration_seconds=total_duration,
        )

        logger.info(f"Job {job_id}: Pipeline finished successfully")
        return {"status": "completed", "job_id": job_id, "slides": unique_content_count}

    except self.MaxRetriesExceededError:
        logger.error(f"Job {job_id}: Max retries exceeded")
        JobManager.update_progress(
            job_id,
            status="failed",
            completed_at=datetime.now().isoformat(),
            error_message="Max retries exceeded",
            current_step_name="Failed: Max retries exceeded",
        )
        cleanup_fn()
        return {"status": "failed", "job_id": job_id, "error": "Max retries exceeded"}

    except Exception as exc:
        tb = traceback.format_exc()
        error_msg = f"{type(exc).__name__}: {str(exc)}"
        logger.error(f"Job {job_id} failed: {error_msg}\n{tb}")

        JobManager.update_progress(
            job_id,
            status="failed",
            completed_at=datetime.now().isoformat(),
            error_message=error_msg,
            current_step_name=f"Failed: {error_msg}",
        )
        cleanup_fn()
        return {"status": "failed", "job_id": job_id, "error": error_msg}
