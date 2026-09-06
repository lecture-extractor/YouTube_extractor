
import os
import cv2
import time
import logging
from PIL import Image
import imagehash
from services.job_manager import JobManager

logger = logging.getLogger(__name__)

class AdaptiveSlideDetector:
    def __init__(self, video_path, detector, classifier):
        self.video_path = video_path
        self.detector = detector
        self.classifier = classifier
        
        # Load configurable thresholds with safe defaults
        self.coarse_interval = float(os.environ.get("ADAPTIVE_COARSE_INTERVAL", 3.0))
        self.burst_interval = float(os.environ.get("ADAPTIVE_BURST_INTERVAL", 0.25))
        self.confirmation_frames = int(os.environ.get("ADAPTIVE_CHANGE_CONFIRMATION_FRAMES", 2))
        
    def _preprocess(self, frame):
        """Perform cheap preprocessing (grayscale, hash, edge)"""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        face_boxes = self.detector.detect_faces(frame)
        is_presenter = self.detector.is_presenter_only_scene(frame, face_boxes)
        pil_img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        dhash = imagehash.dhash(pil_img)
        edge_mask = self.detector.compute_text_edges(gray)
        return gray, face_boxes, is_presenter, dhash, edge_mask

    def process(self, slides_dir, job_id=None, fps=30.0, total_frames=0):
        cap = cv2.VideoCapture(self.video_path)
        if not cap.isOpened():
            logger.error("AdaptiveSlideDetector: Failed to open video.")
            return []
            
        actual_fps = cap.get(cv2.CAP_PROP_FPS)
        if actual_fps > 0:
            fps = actual_fps
            
        coarse_step = max(1, int(fps * self.coarse_interval))
        burst_step = max(1, int(fps * self.burst_interval))
        
        slide_metadata_list = []
        slide_id = 0
        unique_content_count = 0
        processed_candidates = 0
        
        prev_accepted_frame = None
        prev_accepted_gray = None
        prev_accepted_hash = None
        prev_accepted_edge = None
        
        state = "STABLE"
        frame_idx = 0
        
        candidate_frame = None
        candidate_gray = None
        candidate_hash = None
        candidate_edge = None
        candidate_timestamp = None
        stable_count = 0
        
        loop_start_time = time.time()

        while frame_idx < total_frames:
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ret, frame = cap.read()
            if not ret or frame is None:
                break
                
            timestamp_seconds = frame_idx / fps
            timestamp_str = f"{int(timestamp_seconds // 3600):02d}:{int((timestamp_seconds % 3600) // 60):02d}:{int(timestamp_seconds % 60):02d}"
            
            gray_curr, face_boxes, is_presenter, dhash_curr, edge_curr = self._preprocess(frame)
            processed_candidates += 1
            
            # Progress Update
            if job_id and (processed_candidates % 10 == 0):
                elapsed = max(0.001, time.time() - loop_start_time)
                avg_speed = processed_candidates / elapsed
                progress = min(100.0, (frame_idx / total_frames) * 100.0)
                JobManager.update_progress(
                    job_id,
                    slides_found=unique_content_count,
                    speed=avg_speed,
                    eta="--:--:--", # Simplified for adaptive loop
                    progress=progress,
                )
            
            if is_presenter:
                state = "STABLE"
                frame_idx += coarse_step
                continue
                
            if prev_accepted_frame is None:
                # Accept first frame
                slide_id += 1
                unique_content_count += 1
                slide_filename = f"slide_{slide_id:04d}.jpg"
                cv2.imwrite(os.path.join(slides_dir, slide_filename), frame)
                
                slide_metadata_list.append({
                    "slide_id": slide_id,
                    "timestamp": timestamp_str,
                    "change_type": "new_slide",
                    "file": f"slides/{slide_filename}",
                })
                
                prev_accepted_frame = frame.copy()
                prev_accepted_gray = gray_curr
                prev_accepted_hash = dhash_curr
                prev_accepted_edge = edge_curr
                
                frame_idx += coarse_step
                continue
                
            if state == "STABLE":
                is_significant, _, _ = self.detector.analyze_change_precomputed(
                    gray_curr, dhash_curr, edge_curr, face_boxes,
                    prev_accepted_gray, prev_accepted_hash, prev_accepted_edge,
                    sensitive=True
                )
                
                if is_significant:
                    logger.info(f"[ADAPTIVE] Possible change detected at t={timestamp_seconds:.2f}s. Entering BURST mode.")
                    state = "BURST"
                    # DO NOT seek back. Start burst from here to confirm stability.
                    candidate_frame = frame.copy()
                    candidate_gray = gray_curr
                    candidate_hash = dhash_curr
                    candidate_edge = edge_curr
                    candidate_timestamp = timestamp_str
                    stable_count = 0
                    frame_idx += burst_step
                else:
                    frame_idx += coarse_step
                    
            elif state == "BURST":
                # We already know it's significant compared to prev_accepted.
                # Now we just need to wait for it to stop changing.
                is_cand_diff, _, _ = self.detector.analyze_change_precomputed(
                    gray_curr, dhash_curr, edge_curr, face_boxes,
                    candidate_gray, candidate_hash, candidate_edge,
                    sensitive=False
                )
                
                if not is_cand_diff:
                    stable_count += 1
                    if stable_count >= self.confirmation_frames:
                        logger.info(f"[ADAPTIVE] Persistent change confirmed at timestamp {candidate_timestamp}.")
                        slide_id += 1
                        unique_content_count += 1
                        slide_filename = f"slide_{slide_id:04d}.jpg"
                        cv2.imwrite(os.path.join(slides_dir, slide_filename), candidate_frame)
                        
                        # We don't have details computed against prev_accepted here directly for classifier,
                        # but we can recompute it or just pass None (classifier handles it).
                        _, _, details = self.detector.analyze_change_precomputed(
                            candidate_gray, candidate_hash, candidate_edge, face_boxes,
                            prev_accepted_gray, prev_accepted_hash, prev_accepted_edge,
                            sensitive=True
                        )
                        
                        change_type = self.classifier.classify(candidate_frame, prev_accepted_frame, details)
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
                        
                        state = "STABLE"
                        logger.info("[ADAPTIVE] Returning to stable sampling.")
                        frame_idx += coarse_step
                        continue
                else:
                    # The frame changed again. Update candidate and reset.
                    candidate_frame = frame.copy()
                    candidate_gray = gray_curr
                    candidate_hash = dhash_curr
                    candidate_edge = edge_curr
                    candidate_timestamp = timestamp_str
                    stable_count = 0
                
                frame_idx += burst_step

        cap.release()
        return slide_metadata_list, unique_content_count, processed_candidates
