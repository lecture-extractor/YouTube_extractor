import os
import sys
import time
import json
import subprocess

worker_code = """
import os
import sys
import time
import json
import cv2

project_dir = sys.argv[1]
video_path = sys.argv[2]

sys.path.insert(0, project_dir)

import services.frame_extractor as fe
import services.slide_detector as sd
import services.parallel_preprocessor as pp
import services.change_classifier as cc

extractor = fe.FrameExtractor(video_path, extraction_interval=2.0)
extractor.validate_video()
frame_generator = extractor.extract_frames()

detector = sd.SlideDetector(sensitivity="medium")
classifier = cc.ChangeClassifier()
preprocessor = pp.ParallelFramePreprocessor(frame_generator, detector, max_workers=4, queue_size=16)

preprocessed_gen = preprocessor.get_preprocessed_frames()

processed_candidates = 0
unique_content_count = 0
slide_id = 0

prev_accepted_frame = None
prev_accepted_gray = None
prev_accepted_hash = None
prev_accepted_edge = None
candidate_frame = None
candidate_gray = None
candidate_hash = None
candidate_edge = None
stable_count = 0
persistence_threshold = 1

start_time = time.perf_counter()
process_start = time.process_time()

for precomputed in preprocessed_gen:
    current_frame = precomputed["frame"]
    gray_curr = precomputed["gray"]
    face_boxes = precomputed["face_boxes"]
    is_presenter = precomputed["is_presenter"]
    dhash_curr = precomputed["dhash"]
    edge_curr = precomputed["edge_mask"]
    
    processed_candidates += 1
    
    if is_presenter:
        candidate_frame = None
        candidate_gray = None
        candidate_hash = None
        candidate_edge = None
        stable_count = 0
        continue
        
    if prev_accepted_frame is None:
        slide_id += 1
        unique_content_count += 1
        prev_accepted_frame = current_frame.copy()
        prev_accepted_gray = gray_curr
        prev_accepted_hash = dhash_curr
        prev_accepted_edge = edge_curr
        continue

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
                    prev_accepted_frame = candidate_frame.copy()
                    prev_accepted_gray = candidate_gray
                    prev_accepted_hash = candidate_hash
                    prev_accepted_edge = candidate_edge
                    candidate_frame = None
                    candidate_gray = None
                    candidate_hash = None
                    candidate_edge = None
                    stable_count = 0
            else:
                candidate_frame = current_frame.copy()
                candidate_gray = gray_curr
                candidate_hash = dhash_curr
                candidate_edge = edge_curr
                stable_count = 0
    else:
        if candidate_frame is not None:
            candidate_frame = None
            candidate_gray = None
            candidate_hash = None
            candidate_edge = None
            stable_count = 0
            
end_time = time.perf_counter()
process_end = time.process_time()

wall_time = end_time - start_time
cpu_time = process_end - process_start

print(json.dumps({
    "wall_time": wall_time,
    "cpu_time": cpu_time,
    "slides": unique_content_count,
    "frames": processed_candidates
}))
"""

with open("benchmark_worker.py", "w") as f:
    f.write(worker_code)

def run_benchmark(project_dir, video_path):
    print(f"\n{'='*50}")
    print(f"BENCHMARKING: {os.path.basename(project_dir)}")
    print(f"{'='*50}")
    
    result = subprocess.run(
        [sys.executable, "benchmark_worker.py", project_dir, video_path],
        capture_output=True, text=True
    )
    
    if result.returncode != 0:
        print(f"Error running benchmark for {project_dir}:")
        print(result.stderr)
        sys.exit(1)
        
    stats = json.loads(result.stdout.strip().split('\n')[-1])
    
    print(f"-> Slides Found: {stats['slides']}")
    print(f"-> Frames Processed: {stats['frames']}")
    print(f"-> Wall Clock Time: {stats['wall_time']:.2f} seconds")
    print(f"-> Main Thread CPU Time: {stats['cpu_time']:.2f} seconds")
    
    return stats

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", default="input/temp_cli.mp4")
    args = parser.parse_args()
    
    base_dir = os.path.abspath(os.path.dirname(__file__))
    baseline_path = os.path.join(base_dir, "HIGH_CPU_EXPENSIVE_PROJECT")
    optimizer_path = os.path.join(base_dir, "OPTIMIZER_SERVER_PROJECT")
    video_path = os.path.abspath(args.video)
    
    if not os.path.exists(video_path):
        print(f"Error: Video not found at {video_path}")
        sys.exit(1)
        
    print(f"Starting benchmark using video: {video_path}")
    b_stats = run_benchmark(baseline_path, video_path)
    o_stats = run_benchmark(optimizer_path, video_path)
    
    print(f"\n{'='*50}")
    print("FINAL BENCHMARK COMPARISON")
    print(f"{'='*50}")
    print(f"{'Metric':<20} | {'Baseline':<15} | {'Optimized':<15} | {'Improvement':<15}")
    print("-" * 70)
    wt_diff = b_stats['wall_time'] - o_stats['wall_time']
    wt_pct = (wt_diff / b_stats['wall_time']) * 100 if b_stats['wall_time'] > 0 else 0
    cpu_diff = b_stats['cpu_time'] - o_stats['cpu_time']
    cpu_pct = (cpu_diff / b_stats['cpu_time']) * 100 if b_stats['cpu_time'] > 0 else 0
    print(f"{'Wall Time (sec)':<20} | {b_stats['wall_time']:<15.2f} | {o_stats['wall_time']:<15.2f} | {wt_pct:+.1f}% ({wt_diff:+.2f}s)")
    print(f"{'CPU Time (sec)':<20} | {b_stats['cpu_time']:<15.2f} | {o_stats['cpu_time']:<15.2f} | {cpu_pct:+.1f}% ({cpu_diff:+.2f}s)")
    print(f"{'Slides Found':<20} | {b_stats['slides']:<15} | {o_stats['slides']:<15} | ")
    print(f"{'Frames Processed':<20} | {b_stats['frames']:<15} | {o_stats['frames']:<15} | ")
    print("=" * 70)
