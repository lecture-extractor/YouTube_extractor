import os
import sys
import time
import subprocess
import psutil
import matplotlib.pyplot as plt

def monitor_cpu(project_dir, video_path):
    print(f"Running benchmark for {os.path.basename(project_dir)}...")
    
    # Start the worker
    proc = subprocess.Popen([sys.executable, "benchmark_worker.py", project_dir, video_path])
    p = psutil.Process(proc.pid)
    
    cpu_measurements = []
    
    try:
        # Wait for process to finish
        while proc.poll() is None:
            # Measure CPU percent (interval=0.05 gives 50ms snapshot)
            cpu = p.cpu_percent(interval=0.05)
            cpu_measurements.append(cpu)
    except psutil.NoSuchProcess:
        pass
        
    return cpu_measurements

def main():
    base_dir = os.path.abspath(os.path.dirname(__file__))
    baseline_path = os.path.join(base_dir, "HIGH_CPU_EXPENSIVE_PROJECT")
    optimizer_path = os.path.join(base_dir, "OPTIMIZER_SERVER_PROJECT")
    video_path = os.path.join(base_dir, "input/temp_cli.mp4")
    
    baseline_cpu = monitor_cpu(baseline_path, video_path)
    # small delay to let system cool down
    time.sleep(1)
    optimized_cpu = monitor_cpu(optimizer_path, video_path)
    
    # Generate time axes (approx 0.05s per measurement)
    t_baseline = [i * 0.05 for i in range(len(baseline_cpu))]
    t_optimized = [i * 0.05 for i in range(len(optimized_cpu))]
    
    plt.figure(figsize=(12, 6))
    
    # Plot Baseline
    plt.plot(t_baseline, baseline_cpu, label='Baseline (HIGH_CPU_EXPENSIVE_PROJECT)', color='red', linewidth=2, alpha=0.8)
    
    # Plot Optimized
    plt.plot(t_optimized, optimized_cpu, label='Optimized (OPTIMIZER_SERVER_PROJECT)', color='green', linewidth=2, alpha=0.8)
    
    plt.title('CPU Usage Over Time (Slide Detection Loop)', fontsize=16)
    plt.xlabel('Time (seconds)', fontsize=12)
    plt.ylabel('CPU Usage (%)', fontsize=12)
    plt.grid(True, linestyle='--', alpha=0.7)
    plt.legend(fontsize=12)
    plt.tight_layout()
    
    output_path = "/Users/adityasrivastava/.gemini/antigravity-ide/brain/e08de82b-76ff-40b3-a5b4-56ecdd74d24d/cpu_benchmark_graph.png"
    plt.savefig(output_path, dpi=150)
    print(f"Graph saved to {output_path}")

if __name__ == "__main__":
    main()
