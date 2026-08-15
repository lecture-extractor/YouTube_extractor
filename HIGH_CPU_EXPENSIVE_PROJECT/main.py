#!/usr/bin/env python3
"""
Main entry point for Offline MP4 Lecture Content Extractor (Phase 1).
Orchestrates video reading, slide detection, change classification, metadata export, and progress tracking.
"""

import os
import sys
import json
import time
import argparse
import logging
from datetime import datetime
from typing import List, Tuple, Dict, Any, Optional

import cv2
import numpy as np

# Add services directory to path if needed (relative imports are fine)
from services.frame_extractor import FrameExtractor, VideoMetadata
from services.slide_detector import SlideDetector
from services.change_classifier import ChangeClassifier
from services.ocr_service import OCRService
from services.ppt_generator import PPTGenerator
from services.pdf_generator import PDFGenerator
from services.youtube_stream import YouTubeStreamResolver
from services.parallel_preprocessor import ParallelFramePreprocessor

# Ensure logs directory exists
os.makedirs("logs", exist_ok=True)

# Configure Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(os.path.join("logs", "app.log"), mode="w"),
        logging.StreamHandler(sys.stderr)  # Keep logs on stderr so stdout is clean for progress/data
    ]
)
# Adjust library logging levels to avoid clutter
logging.getLogger("PIL").setLevel(logging.WARNING)

logger = logging.getLogger("main")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Offline MP4 Lecture Content Extractor (Enhanced) - Phase 1"
    )
    parser.add_argument(
        "--video",
        type=str,
        required=True,
        help="Path to the local MP4 educational lecture video."
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="outputs",
        help="Directory where slides and metadata will be saved."
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=None,
        help="Frame extraction interval in seconds (default: None, auto-calculated based on video duration)."
    )
    parser.add_argument(
        "--sensitivity",
        type=str,
        choices=["low", "medium", "high"],
        default="medium",
        help="Sensitivity of content change detection (default: medium)."
    )
    parser.add_argument(
        "--webcam-regions",
        type=float,
        nargs="+",
        action="append",
        help="Webcam ignore bounding box as 'ymin xmin ymax xmax' (normalized 0.0 to 1.0). "
             "Can be specified multiple times."
    )
    parser.add_argument(
        "--ignore-bottom",
        type=float,
        default=0.08,
        help="Bottom percentage of frame to ignore (e.g. video player controls, default 0.08)."
    )
    parser.add_argument(
        "--ignore-top",
        type=float,
        default=0.0,
        help="Top percentage of frame to ignore (e.g. header banners, default 0.0)."
    )
    parser.add_argument(
        "--persistence-frames",
        "-p",
        type=int,
        default=1,
        help="Number of consecutive frames a change must remain stable before being saved (default: 1)."
    )
    parser.add_argument(
        "--ocr",
        action="store_true",
        help="Perform OCR processing on saved slides after frame extraction completes."
    )
    parser.add_argument(
        "--ocr-only",
        action="store_true",
        help="Run OCR directly on existing extracted slides from outputs/slide_metadata.json (skipping frame extraction)."
    )
    parser.add_argument(
        "--ppt",
        action="store_true",
        help="Automatically generate the PPT presentation."
    )
    parser.add_argument(
        "--ppt-only",
        action="store_true",
        help="Run PPT presentation generation directly from existing outputs (skipping video extraction and OCR phases)."
    )
    parser.add_argument(
        "--pdf",
        action="store_true",
        help="Automatically convert the PPT presentation to PDF."
    )
    parser.add_argument(
        "--pdf-only",
        action="store_true",
        help="Run PDF export directly from existing PPT presentation (skipping other phases)."
    )
    parser.add_argument(
        "--soffice-path",
        type=str,
        default=None,
        help="Custom path to the LibreOffice soffice executable."
    )
    return parser.parse_args()


def format_seconds(seconds: float) -> str:
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def check_text_addition(new_text: str, old_text: str) -> bool:
    """Returns True if new_text contains substantial new content compared to old_text."""
    n_words = set(new_text.lower().split())
    o_words = set(old_text.lower().split())
    added_words = n_words - o_words
    return len(added_words) >= 3


def process_lecture(args: argparse.Namespace) -> None:
    start_time = time.time()
    
    # Resolve paths
    output_dir = os.path.abspath(args.output_dir)
    slides_dir = os.path.join(output_dir, "slides")
    metadata_path = os.path.join(output_dir, "slide_metadata.json")
    
    video_path = args.video
    cleanup_fn = lambda: None
    
    if YouTubeStreamResolver.is_youtube_url(video_path):
        logger.info("Processing YouTube stream using hybrid architecture...")
        try:
            metadata, frame_generator, cleanup_fn = YouTubeStreamResolver.process_youtube_video(video_path, interval=args.interval)
        except Exception as e:
            logger.error(f"Failed to process YouTube link: {e}")
            print(f"\n[ERROR] YouTube stream processing failed: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        video_path = os.path.abspath(video_path)
        extractor = FrameExtractor(video_path, extraction_interval=args.interval)
        try:
            extractor.validate_video()
            metadata = extractor.get_metadata()
            frame_generator = extractor.extract_frames()
        except Exception as e:
            logger.error(f"Initialization/Validation Failed: {str(e)}", exc_info=True)
            print(f"\n[ERROR] Video validation failed: {str(e)}", file=sys.stderr)
            sys.exit(1)

    # Save Video Metadata JSON
    video_metadata_path = os.path.join(output_dir, "video_metadata.json")
    os.makedirs(output_dir, exist_ok=True)
    try:
        with open(video_metadata_path, "w", encoding="utf-8") as f:
            json.dump({
                "title": getattr(metadata, "title", "Lecture Video"),
                "video_path": metadata.video_path,
                "duration": metadata.duration_seconds,
                "width": metadata.width,
                "height": metadata.height,
                "fps": metadata.fps,
                "total_frames": metadata.total_frames
            }, f, indent=4)
    except Exception as e:
        logger.error(f"Failed to save video metadata JSON: {e}")

    # If PDF-only mode is selected, run only the PDF Generator
    if args.pdf_only:
        logger.info("Running standalone PDF export layer...")
        pptx_path = os.path.join(output_dir, "lecture_presentation.pptx")
        pdf_path = os.path.join(output_dir, "lecture_presentation.pdf")
        pdf_gen = PDFGenerator(output_dir=output_dir, soffice_path=args.soffice_path)
        success = pdf_gen.convert(pptx_path=pptx_path, pdf_path=pdf_path)
        if success:
            print(f"\n[SUCCESS] PDF export completed successfully.")
        else:
            print(f"\n[ERROR] PDF export failed. Check logs/pdf_generator.log", file=sys.stderr)
            sys.exit(1)
        return

    # If PPT-only mode is selected, run only the PPT Generator
    if args.ppt_only:
        logger.info("Running standalone PPT generation layer (skipping extraction, OCR, and AI stages)...")
        ppt_gen = PPTGenerator(output_dir=output_dir)
        success = ppt_gen.generate()
        if success:
            print(f"\n[SUCCESS] PowerPoint presentation generated successfully.")
            print(f"Presentation File: {ppt_gen.ppt_path}")
        else:
            print(f"\n[ERROR] PowerPoint generation failed. Check logs/ppt_generator.log", file=sys.stderr)
            sys.exit(1)
        return

    # OCR-only is preserved for running standalone OCR on existing extracted slides

    # If OCR-only mode is selected, run only the OCR Service
    if args.ocr_only:
        logger.info("Running standalone OCR extraction layer (skipping frame extraction)...")
        ocr_results_path = os.path.join(output_dir, "ocr_results.json")
        ocr_summary_path = os.path.join(output_dir, "ocr_summary.json")
        
        ocr_service = OCRService()
        success = ocr_service.process_slides(
            slides_dir=slides_dir,
            metadata_path=metadata_path,
            output_results_path=ocr_results_path,
            output_summary_path=ocr_summary_path
        )
        if success:
            print(f"\n[SUCCESS] OCR extraction completed successfully.")
            print(f"Results File: {ocr_results_path}")
            print(f"Summary File: {ocr_summary_path}")
        else:
            print(f"\n[WARNING] OCR extraction completed with failures. Check logs/ocr.log")
        return

    # Create output directories
    os.makedirs(slides_dir, exist_ok=True)

    logger.info("Starting Offline MP4 Lecture Content Extractor...")
    logger.info(f"Input Video: {video_path}")
    logger.info(f"Output Directory: {output_dir}")
    logger.info(f"Extraction Interval: {args.interval}s")
    logger.info(f"Sensitivity: {args.sensitivity}")

    # FrameExtractor is initialized and validated in the path setup above

    print("\n" + "=" * 50)
    print(" LECTURE VIDEO METADATA")
    print("=" * 50)
    print(f"File Path:      {metadata.video_path}")
    print(f"Duration:       {metadata.duration_str} ({metadata.duration_seconds:.2f}s)")
    print(f"Resolution:     {metadata.resolution_str}")
    print(f"FPS:            {metadata.fps:.2f}")
    print(f"Total Frames:   {metadata.total_frames}")
    print(f"Est. Proc Time: {format_seconds(metadata.estimated_processing_time_seconds)}")
    print("=" * 50 + "\n")

    # Format webcam ignore regions
    webcam_boxes = []
    if args.webcam_regions:
        for region in args.webcam_regions:
            if len(region) != 4:
                logger.error(f"Invalid webcam region format: {region}. Must have 4 values.")
                print(f"[ERROR] Webcam regions must have exactly 4 values (ymin xmin ymax xmax)", file=sys.stderr)
                sys.exit(1)
            webcam_boxes.append(tuple(region))
    
    # Initialize detector and classifier
    detector = SlideDetector(
        sensitivity=args.sensitivity,
        ignore_regions=webcam_boxes,
        ignore_bottom_ratio=args.ignore_bottom,
        ignore_top_ratio=args.ignore_top
    )
    classifier = ChangeClassifier()

    from difflib import SequenceMatcher

    slide_metadata_list = []
    slide_id = 0
    unique_content_count = 0
    
    prev_accepted_frame = None
    prev_accepted_gray = None
    prev_accepted_hash = None
    prev_accepted_edge = None

    # Resolve interval if None
    resolved_interval = args.interval
    if resolved_interval is None:
        duration = metadata.duration_seconds
        if duration is None:
            duration = 0.0
        if duration <= 600:
            resolved_interval = 2.0
        elif duration <= 1800:
            resolved_interval = 3.0
        elif duration <= 3600:
            resolved_interval = 4.0
        else:
            resolved_interval = 5.0

    fps = metadata.fps
    if fps is None or fps <= 0:
        fps = 30.0
        
    resolved_interval_val = resolved_interval if resolved_interval is not None else 2.0
    candidate_step = max(1, int(round(fps * resolved_interval_val)))
    
    total_frames = metadata.total_frames
    if total_frames is None or total_frames < 0:
        duration_val = duration if duration is not None else 0.0
        total_frames = int(duration_val * fps)
        
    candidate_step_val = candidate_step if (candidate_step is not None and candidate_step > 0) else 1
    total_frames_val = total_frames if total_frames is not None else 0
    total_candidates = max(1, int(total_frames_val / candidate_step_val))

    processed_candidates = 0
    print("Processing video frames...")
    print(f"Progress: [                                        ] 0.0% | Captured: 0 | Speed: 0 fps | ETA: --:--:--", end="\r")

    loop_start_time = time.time()

    candidate_frame = None
    candidate_gray = None
    candidate_hash = None
    candidate_edge = None
    candidate_timestamp = None
    stable_count = 0
    persistence_threshold = args.persistence_frames

    preprocessor = ParallelFramePreprocessor(frame_generator, detector)
    preprocessed_gen = preprocessor.get_preprocessed_frames()

    try:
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

            # Skip presenter face-only scenes (talking heads)
            if is_presenter:
                # Reset candidate on presenter scenes
                candidate_frame = None
                candidate_gray = None
                candidate_hash = None
                candidate_edge = None
                stable_count = 0
                
                elapsed_time = time.time() - loop_start_time
                if elapsed_time is None or elapsed_time <= 0:
                    elapsed_time = 0.001
                
                processed_candidates_val = processed_candidates if processed_candidates is not None else 0
                total_candidates_val = total_candidates if (total_candidates is not None and total_candidates > 0) else 1
                
                avg_speed = processed_candidates_val / elapsed_time if elapsed_time > 0 else 0
                percent_complete = min(100.0, (processed_candidates_val / total_candidates_val) * 100)
                remaining_candidates = max(0, total_candidates_val - processed_candidates_val)
                
                avg_speed_val = avg_speed if avg_speed is not None else 0.0
                eta_seconds = remaining_candidates / avg_speed_val if avg_speed_val > 0 else 0
                eta_str = format_seconds(eta_seconds) if eta_seconds > 0 else "--:--:--"
                bar_width = 40
                percent_complete_val = percent_complete if percent_complete is not None else 0.0
                filled_chars = int(round(percent_complete_val / 100 * bar_width))
                progress_bar = "#" * filled_chars + " " * (bar_width - filled_chars)
                print(
                    f"Progress: [{progress_bar}] {percent_complete:.1f}% | "
                    f"Captured: {unique_content_count} | "
                    f"Speed: {avg_speed:.1f} frames/s | "
                    f"ETA: {eta_str}",
                    end="\r"
                )
                continue

            # First frame baseline
            if prev_accepted_frame is None:
                slide_id += 1
                unique_content_count += 1
                slide_filename = f"slide_{slide_id:04d}.jpg"
                slide_filepath = os.path.join(slides_dir, slide_filename)
                
                cv2.imwrite(slide_filepath, current_frame)
                
                metadata_entry = {
                    "slide_id": slide_id,
                    "timestamp": timestamp_str,
                    "change_type": "new_slide",
                    "file": f"slides/{slide_filename}"
                }
                slide_metadata_list.append(metadata_entry)
                
                logger.info(f"Saved baseline slide {slide_filename} at {timestamp_str}")
                prev_accepted_frame = current_frame.copy()
                prev_accepted_gray = gray_curr
                prev_accepted_hash = dhash_curr
                prev_accepted_edge = edge_curr
                continue

            # Visual change analysis compared to the previously accepted slide
            is_significant, score, details = detector.analyze_change_precomputed(
                gray_curr, dhash_curr, edge_curr, face_boxes,
                prev_accepted_gray, prev_accepted_hash, prev_accepted_edge,
                sensitive=True
            )
            
            if is_significant:
                if candidate_frame is None:
                    # Start stabilization check
                    candidate_frame = current_frame.copy()
                    candidate_gray = gray_curr
                    candidate_hash = dhash_curr
                    candidate_edge = edge_curr
                    candidate_timestamp = timestamp_str
                    stable_count = 0
                    logger.info(f"New candidate change detected at {timestamp_str}, starting stabilization check...")
                else:
                    # Check if stable against candidate frame
                    is_cand_diff, cand_score, cand_details = detector.analyze_change_precomputed(
                        gray_curr, dhash_curr, edge_curr, face_boxes,
                        candidate_gray, candidate_hash, candidate_edge,
                        sensitive=False
                    )
                    if not is_cand_diff:
                        stable_count += 1
                        logger.info(f"Candidate stable for {stable_count}/{persistence_threshold} frames.")
                        if stable_count >= persistence_threshold:
                            slide_id += 1
                            unique_content_count += 1
                            slide_filename = f"slide_{slide_id:04d}.jpg"
                            slide_filepath = os.path.join(slides_dir, slide_filename)
                            cv2.imwrite(slide_filepath, candidate_frame)
                            
                            change_type = classifier.classify(candidate_frame, prev_accepted_frame, details)
                            metadata_entry = {
                                "slide_id": slide_id,
                                "timestamp": candidate_timestamp,
                                "change_type": change_type,
                                "file": f"slides/{slide_filename}"
                            }
                            slide_metadata_list.append(metadata_entry)
                            
                            logger.info(f"Saved Slide {slide_id} at {candidate_timestamp} after stabilization (visual-only): edge_change={details.get('edge_change_ratio', 0.0):.4f}")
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
                        # Frame is still changing
                        logger.info(f"Candidate changed at {timestamp_str} before stabilizing. Resetting candidate.")
                        candidate_frame = current_frame.copy()
                        candidate_gray = gray_curr
                        candidate_hash = dhash_curr
                        candidate_edge = edge_curr
                        candidate_timestamp = timestamp_str
                        stable_count = 0
            else:
                if candidate_frame is not None:
                    logger.info(f"Candidate reverted to accepted slide at {timestamp_str}. Resetting candidate.")
                    candidate_frame = None
                    candidate_gray = None
                    candidate_hash = None
                    candidate_edge = None
                    candidate_timestamp = None
                    stable_count = 0

            # Update CLI Progress
            elapsed_time = time.time() - loop_start_time
            if elapsed_time is None or elapsed_time <= 0:
                elapsed_time = 0.001
                
            processed_candidates_val = processed_candidates if processed_candidates is not None else 0
            total_candidates_val = total_candidates if (total_candidates is not None and total_candidates > 0) else 1
            
            avg_speed = processed_candidates_val / elapsed_time if elapsed_time > 0 else 0
            percent_complete = min(100.0, (processed_candidates_val / total_candidates_val) * 100)
            remaining_candidates = max(0, total_candidates_val - processed_candidates_val)
            meta_duration = metadata.duration_seconds
            
            avg_speed_val = avg_speed if avg_speed is not None else 0.0
            eta_seconds = remaining_candidates / avg_speed_val if avg_speed_val > 0 else 0
            eta_str = format_seconds(eta_seconds) if eta_seconds > 0 else "--:--:--"
            bar_width = 40
            percent_complete_val = percent_complete if percent_complete is not None else 0.0
            filled_chars = int(round(percent_complete_val / 100 * bar_width))
            progress_bar = "#" * filled_chars + " " * (bar_width - filled_chars)
            print(
                f"Progress: [{progress_bar}] {percent_complete:.1f}% | "
                f"Captured: {unique_content_count} | "
                f"Speed: {avg_speed:.1f} frames/s | "
                f"ETA: {eta_str}",
                end="\r"
            )

    except KeyboardInterrupt:
        logger.warning("Extraction process interrupted by user.")
        print("\n[WARNING] Process interrupted by user. Saving partial results.")
    except Exception as e:
        import traceback
        import sys
        logger.error(f"Processing error: {str(e)}", exc_info=True)
        exc_type, exc_value, exc_traceback = sys.exc_info()
        tb_list = traceback.extract_tb(exc_traceback)
        if tb_list:
            last_traceback = tb_list[-1]
            file_name = last_traceback.filename
            line_number = last_traceback.lineno
            func_name = last_traceback.name
            print(f"\n[ERROR] Exception in file '{file_name}' at line {line_number} in {func_name}: {e}", file=sys.stderr)
        else:
            print(f"\n[ERROR] An unexpected error occurred: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)
    finally:
        cleanup_fn()

    # Clean final CLI output line
    print()

    # Save Slide Metadata JSON
    try:
        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(slide_metadata_list, f, indent=4)
        logger.info(f"Successfully exported metadata to {metadata_path}")
    except Exception as e:
        logger.error(f"Failed to save metadata JSON: {str(e)}", exc_info=True)
        print(f"[ERROR] Failed to save metadata JSON: {str(e)}", file=sys.stderr)

    # Save OCR JSON outputs from post-hoc parallel pass
    ocr_results_path = os.path.join(output_dir, "ocr_results.json")
    ocr_summary_path = os.path.join(output_dir, "ocr_summary.json")
    
    if args.ocr or args.ppt or args.pdf:
        print("\nRunning post-hoc parallel OCR on saved slides...")
        ocr_service = OCRService()
        ocr_service.process_slides_parallel(
            slides_dir=slides_dir,
            metadata_path=metadata_path,
            output_results_path=ocr_results_path,
            output_summary_path=ocr_summary_path
        )

    # PPT Presentation Layer
    if args.ppt:
        logger.info("Starting integrated PPT presentation generation phase (--ppt)...")
        try:
            ppt_gen = PPTGenerator(output_dir=output_dir)
            success = ppt_gen.generate()
            if success:
                logger.info("Integrated PPT presentation generated successfully.")
            else:
                logger.error("Integrated PPT presentation generation failed.")
        except Exception as e:
            logger.error(f"Failed during integrated PPT presentation generation: {str(e)}")
            print(f"\n[ERROR] PPT presentation generation failed: {str(e)}", file=sys.stderr)

    # PDF Export Layer
    if args.pdf:
        logger.info("Starting integrated PDF export phase (--pdf)...")
        try:
            pptx_path = os.path.join(output_dir, "lecture_presentation.pptx")
            pdf_path = os.path.join(output_dir, "lecture_presentation.pdf")
            pdf_gen = PDFGenerator(output_dir=output_dir, soffice_path=args.soffice_path)
            success = pdf_gen.convert(pptx_path=pptx_path, pdf_path=pdf_path)
            if success:
                logger.info("Integrated PDF export completed successfully.")
            else:
                logger.error("Integrated PDF export failed.")
        except Exception as e:
            logger.error(f"Failed during integrated PDF export: {str(e)}")
            print(f"\n[ERROR] PDF export failed: {str(e)}", file=sys.stderr)

    total_execution_time = time.time() - start_time
    print("\n" + "=" * 50)
    print(" EXTRACTION COMPLETED SUCCESSFULLY")
    print("=" * 50)
    print(f"Total Slides Captured:   {unique_content_count}")
    print(f"Total Execution Time:    {format_seconds(total_execution_time)}")
    print(f"Outputs Folder:          {output_dir}")
    print(f"Slides Folder:           {slides_dir}")
    print(f"Metadata File:           {metadata_path}")
    print(f"Log File:                {os.path.join('logs', 'app.log')}")
    print("=" * 50 + "\n")

    logger.info(f"Extraction completed in {total_execution_time:.2f}s. Captured {unique_content_count} unique frames.")


if __name__ == "__main__":
    args = parse_arguments()
    process_lecture(args)
