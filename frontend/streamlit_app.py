import os
import sys
import json
import time
import logging
import shutil
import cv2
import numpy as np
import streamlit as st

logger = logging.getLogger("frontend.app")

# Append parent directory to path to import services correctly
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.frame_extractor import FrameExtractor, VideoMetadata
from services.slide_detector import SlideDetector
from services.change_classifier import ChangeClassifier
from services.ocr_service import OCRService
from services.ppt_generator import PPTGenerator
from services.pdf_generator import PDFGenerator
from services.youtube_stream import YouTubeStreamResolver
from services.parallel_preprocessor import ParallelFramePreprocessor

# Define paths
OUTPUT_DIR = os.path.abspath("outputs")
SLIDES_DIR = os.path.join(OUTPUT_DIR, "slides")
METADATA_PATH = os.path.join(OUTPUT_DIR, "slide_metadata.json")
OCR_RESULTS_PATH = os.path.join(OUTPUT_DIR, "ocr_results.json")
OCR_SUMMARY_PATH = os.path.join(OUTPUT_DIR, "ocr_summary.json")
VIDEO_METADATA_PATH = os.path.join(OUTPUT_DIR, "video_metadata.json")
PPTX_PATH = os.path.join(OUTPUT_DIR, "lecture_presentation.pptx")
PDF_PATH = os.path.join(OUTPUT_DIR, "lecture_presentation.pdf")

# Page Configuration
st.set_page_config(
    page_title="Lecture Extractor",
    page_icon="book",
    layout="centered",
    initial_sidebar_state="collapsed"
)

# Custom Style for Step status card
st.markdown("""
<style>
    .step-card {
        background-color: rgba(128, 128, 128, 0.03);
        border: 1px solid rgba(128, 128, 128, 0.12);
        border-radius: 12px;
        padding: 24px;
        margin-bottom: 24px;
        margin-top: 10px;
    }
    .step-item {
        display: flex;
        align-items: center;
        margin-bottom: 12px;
        font-size: 16px;
    }
    .step-icon {
        margin-right: 12px;
        font-weight: bold;
    }
    .step-completed {
        color: #10b981;
    }
    .step-active {
        color: #3b82f6;
        font-weight: 600;
    }
    .step-pending {
        color: #94a3b8;
    }
</style>
""", unsafe_allow_html=True)


# Helper function to format seconds
def format_seconds(seconds: float) -> str:
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


# Check if existing outputs are present
def check_existing_outputs():
    required_files = [
        METADATA_PATH, OCR_RESULTS_PATH,
        PPTX_PATH, PDF_PATH
    ]
    return all(os.path.exists(f) for f in required_files)


# Initialize Session States
if "processed" not in st.session_state:
    st.session_state.processed = check_existing_outputs()
if "processing" not in st.session_state:
    st.session_state.processing = False


# Render dynamic checklist
def render_status(current_step, slide_count=0, speed=0.0, eta="--:--:--"):
    steps = [
        ("Slide Detection & Content Filtering (Visual Only)", ""),
        ("Post-Hoc Parallel OCR & PPT Generation", ""),
        ("Creating PDF Document (LibreOffice)", ""),
    ]
    
    html = "<div class='step-card'>"
    html += "<h3 style='margin-top:0;'>Processing Status</h3>"
    
    for idx, (name, icon) in enumerate(steps):
        step_num = idx + 1
        if step_num < current_step:
            html += f"<div class='step-item step-completed'><span class='step-icon'>[DONE]</span> {name} (Completed)</div>"
        elif step_num == current_step:
            html += f"<div class='step-item step-active'><span class='step-icon'>[WAIT]</span> Step {step_num}/3: {name} (In Progress...)</div>"
        else:
            html += f"<div class='step-item step-pending'><span class='step-icon'>[ ]</span> {name} (Pending...)</div>"
            
    if current_step == 1:
        html += f"<div style='margin-top: 16px; padding-top: 12px; border-top: 1px solid rgba(128, 128, 128, 0.1); font-size: 14px; color: gray;'>"
        html += f"Slides Captured: <strong>{slide_count}</strong> | Speed: <strong>{speed:.1f} frames/s</strong> | ETA: <strong>{eta}</strong>"
        html += f"</div>"
        
    html += "</div>"
    return html


# Main Page Header
st.title("Lecture Video Extractor")
st.markdown("Convert YouTube lectures into clean PPT/PDF as fast as possible.")

# Ingestion URL input
youtube_url = st.text_input("Enter YouTube Video URL:", placeholder="e.g. https://www.youtube.com/watch?v=...")

# Generate trigger
if st.button("Extract Lecture", type="primary", use_container_width=True):
    if not youtube_url:
        st.warning("Please enter a valid YouTube URL.")
    elif not YouTubeStreamResolver.is_youtube_url(youtube_url):
        st.warning("Please enter a valid YouTube URL (youtube.com or youtu.be).")
    else:
        st.session_state.processing = True
        st.session_state.processed = False
        st.session_state.youtube_url = youtube_url
        st.rerun()


# ==========================================
# PIPELINE EXECUTION
# ==========================================
if st.session_state.processing:
    # Render Status
    status_slot = st.empty()
    status_slot.markdown(render_status(1), unsafe_allow_html=True)
    
    try:
        url = st.session_state.youtube_url
        
        # Stream resolving (None indicates adaptive frame sampling)
        metadata, frame_gen, cleanup_fn = YouTubeStreamResolver.process_youtube_video(url, interval=None)
        
        # Save Video Metadata JSON
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        with open(VIDEO_METADATA_PATH, "w", encoding="utf-8") as f:
            json.dump({
                "title": getattr(metadata, "title", "Lecture Video"),
                "video_path": metadata.video_path,
                "duration": metadata.duration_seconds,
                "width": metadata.width,
                "height": metadata.height,
                "fps": metadata.fps,
                "total_frames": metadata.total_frames
            }, f, indent=4)

        # Detector initializer (sensitivity="medium")
        detector = SlideDetector(sensitivity="medium")
        classifier = ChangeClassifier()
        ocr_service = OCRService()
        
        # Clear out previous slides directory
        if os.path.exists(SLIDES_DIR):
            shutil.rmtree(SLIDES_DIR, ignore_errors=True)
        os.makedirs(SLIDES_DIR, exist_ok=True)
        
        slide_metadata_list = []
        slide_id = 0
        
        prev_accepted_frame = None
        prev_accepted_gray = None
        prev_accepted_hash = None
        prev_accepted_edge = None
        
        # Calculate adaptive candidate steps
        resolved_interval = 2.0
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
        
        loop_start_time = time.time()
        
        candidate_frame = None
        candidate_gray = None
        candidate_hash = None
        candidate_edge = None
        candidate_timestamp = None
        stable_count = 0
        persistence_threshold = 1

        # Step 1: Slide Detection & Filtering (Visual Only)
        preprocessor = ParallelFramePreprocessor(frame_gen, detector)
        preprocessed_gen = preprocessor.get_preprocessed_frames()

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
            
            # Live UI calculations
            elapsed_time = time.time() - loop_start_time
            if elapsed_time is None or elapsed_time <= 0:
                elapsed_time = 0.001
                
            processed_candidates_val = processed_candidates if processed_candidates is not None else 0
            total_candidates_val = total_candidates if (total_candidates is not None and total_candidates > 0) else 1
            
            avg_speed = processed_candidates_val / elapsed_time if elapsed_time > 0 else 0
            remaining_candidates = max(0, total_candidates_val - processed_candidates_val)
            
            avg_speed_val = avg_speed if avg_speed is not None else 0.0
            eta_seconds = remaining_candidates / avg_speed_val if avg_speed_val > 0 else 0
            eta_str = format_seconds(eta_seconds) if eta_seconds > 0 else "--:--:--"
            
            # Update checklist status in real time
            status_slot.markdown(render_status(1, slide_id, avg_speed, eta_str), unsafe_allow_html=True)
            
            if is_presenter:
                candidate_frame = None
                candidate_gray = None
                candidate_hash = None
                candidate_edge = None
                stable_count = 0
                continue
                
            # First baseline slide
            if prev_accepted_frame is None:
                slide_id += 1
                slide_filename = f"slide_{slide_id:04d}.jpg"
                slide_filepath = os.path.join(SLIDES_DIR, slide_filename)
                cv2.imwrite(slide_filepath, current_frame)
                
                slide_metadata_list.append({
                    "slide_id": slide_id,
                    "timestamp": timestamp_str,
                    "change_type": "new_slide",
                    "file": f"slides/{slide_filename}"
                })
                
                prev_accepted_frame = current_frame.copy()
                prev_accepted_gray = gray_curr
                prev_accepted_hash = dhash_curr
                prev_accepted_edge = edge_curr
                continue
                
            # Change evaluation
            is_sig, score, details = detector.analyze_change_precomputed(
                gray_curr, dhash_curr, edge_curr, face_boxes,
                prev_accepted_gray, prev_accepted_hash, prev_accepted_edge,
                sensitive=True
            )
            
            if is_sig:
                if candidate_frame is None:
                    candidate_frame = current_frame.copy()
                    candidate_gray = gray_curr
                    candidate_hash = dhash_curr
                    candidate_edge = edge_curr
                    candidate_timestamp = timestamp_str
                    stable_count = 0
                else:
                    is_cand_diff, cand_score, cand_details = detector.analyze_change_precomputed(
                        gray_curr, dhash_curr, edge_curr, face_boxes,
                        candidate_gray, candidate_hash, candidate_edge,
                        sensitive=False
                    )
                    if not is_cand_diff:
                        stable_count += 1
                        if stable_count >= persistence_threshold:
                            slide_id += 1
                            slide_filename = f"slide_{slide_id:04d}.jpg"
                            slide_filepath = os.path.join(SLIDES_DIR, slide_filename)
                            cv2.imwrite(slide_filepath, candidate_frame)
                            
                            change_type = classifier.classify(candidate_frame, prev_accepted_frame, details)
                            slide_metadata_list.append({
                                "slide_id": slide_id,
                                "timestamp": candidate_timestamp,
                                "change_type": change_type,
                                "file": f"slides/{slide_filename}"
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
                    
        # Write Slide metadata
        with open(METADATA_PATH, "w", encoding="utf-8") as f:
            json.dump(slide_metadata_list, f, indent=4)
            
        # Step 2: OCR & PPT Generation
        status_slot.markdown(render_status(2), unsafe_allow_html=True)
        ocr_service.process_slides_parallel(
            slides_dir=SLIDES_DIR,
            metadata_path=METADATA_PATH,
            output_results_path=OCR_RESULTS_PATH,
            output_summary_path=OCR_SUMMARY_PATH
        )
        
        ppt_gen = PPTGenerator(output_dir=OUTPUT_DIR)
        ppt_gen.generate()
        
        # Step 3: PDF Export
        status_slot.markdown(render_status(3), unsafe_allow_html=True)
        pdf_gen = PDFGenerator(output_dir=OUTPUT_DIR)
        pdf_gen.convert(PPTX_PATH, PDF_PATH)
        
        # Complete
        status_slot.markdown("<div class='step-completed'>🎉 Lecture processing completed successfully!</div>", unsafe_allow_html=True)
        time.sleep(1)
        
        st.session_state.processed = check_existing_outputs()
        st.session_state.processing = False
        st.rerun()
        
    except Exception as e:
        import traceback
        import sys
        exc_type, exc_value, exc_traceback = sys.exc_info()
        tb_list = traceback.extract_tb(exc_traceback)
        if tb_list:
            last_traceback = tb_list[-1]
            file_name = last_traceback.filename
            line_number = last_traceback.lineno
            func_name = last_traceback.name
            err_msg = f"Error in file '{file_name}' at line {line_number} in {func_name}: {e}"
        else:
            err_msg = f"Processing failed: {e}"
            
        logger.error(err_msg, exc_info=True)
        traceback.print_exc()  # Print full traceback to console
        sys.stderr.write(traceback.format_exc()) # Print full traceback to stderr
        st.error(err_msg)
        st.session_state.processing = False
        st.session_state.processed = False


# ==========================================
# RESULTS DISPLAY (ONE PAGE RESULTS)
# ==========================================
if st.session_state.processed and not st.session_state.processing:
    try:
        # Load output data
        with open(METADATA_PATH, "r", encoding="utf-8") as f:
            slides = json.load(f)
        
        video_title = "Educational Lecture Presentation"
        video_duration_str = "N/A"
        if os.path.exists(VIDEO_METADATA_PATH):
            with open(VIDEO_METADATA_PATH, "r", encoding="utf-8") as f:
                v_meta = json.load(f)
                video_title = v_meta.get("title", video_title)
                duration_seconds = v_meta.get("duration", 0.0)
                if duration_seconds > 0:
                    video_duration_str = format_seconds(duration_seconds)
            
        st.markdown("---")
        st.header(video_title)
        
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Slides Found", len(slides))
        with col2:
            st.metric("Lecture Duration", video_duration_str)
            
        # Downloads Section
        st.subheader("📥 Downloads")
        col_ppt, col_pdf = st.columns(2)
        with col_ppt:
            if os.path.exists(PPTX_PATH):
                with open(PPTX_PATH, "rb") as f:
                    st.download_button(
                        label="Download PPTX Presentation",
                        data=f,
                        file_name="lecture_presentation.pptx",
                        mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                        type="primary",
                        use_container_width=True
                    )
        with col_pdf:
            if os.path.exists(PDF_PATH):
                with open(PDF_PATH, "rb") as f:
                    st.download_button(
                        label="Download PDF Document",
                        data=f,
                        file_name="lecture_presentation.pdf",
                        mime="application/pdf",
                        type="primary",
                        use_container_width=True
                    )
                    
        # Compact Slide Thumbnail Gallery
        st.markdown("---")
        with st.expander("🖼️ View Extracted Slide Screenshots Gallery", expanded=False):
            cols = st.columns(3)
            for idx, s in enumerate(slides):
                with cols[idx % 3]:
                    thumb_path = os.path.join(OUTPUT_DIR, s["file"])
                    if os.path.exists(thumb_path):
                        st.image(thumb_path, use_container_width=True)
                        st.caption(f"Slide {s['slide_id']} ({s['timestamp']})")
                        
    except Exception as e:
        st.error(f"Failed to load compiled assets: {e}")
