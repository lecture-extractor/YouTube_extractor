import cv2
import numpy as np
import os

def create_mock_lecture(video_path: str):
    """
    Synthesize an 800x600 mock educational lecture video (15 seconds, 10 FPS).
    """
    os.makedirs(os.path.dirname(os.path.abspath(video_path)), exist_ok=True)
    
    width, height = 800, 600
    fps = 10
    duration_secs = 15
    total_frames = fps * duration_secs
    
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(video_path, fourcc, fps, (width, height))
    
    # Define color palette (harmonious dark/light themes)
    bg_color = (245, 245, 245)      # Light gray background
    text_color = (40, 40, 40)        # Dark gray text
    accent_color = (220, 50, 50)     # Red accent for drawings
    webcam_bg = (180, 180, 180)     # Gray box for webcam
    
    for frame_idx in range(total_frames):
        # Create default empty frame with background color
        frame = np.full((height, width, 3), bg_color, dtype=np.uint8)
        
        sec = frame_idx / fps
        
        # Draw base structure for current segment
        if sec < 3.0:
            # Slide 1: Introduction to Machine Learning
            cv2.putText(frame, "Slide 1: Intro to Machine Learning", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.0, text_color, 2, cv2.LINE_AA)
            cv2.putText(frame, "- What is Machine Learning?", (80, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.8, text_color, 2, cv2.LINE_AA)
            
        elif 3.0 <= sec < 6.0:
            # Slide 1: Add a new bullet point
            cv2.putText(frame, "Slide 1: Intro to Machine Learning", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.0, text_color, 2, cv2.LINE_AA)
            cv2.putText(frame, "- What is Machine Learning?", (80, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.8, text_color, 2, cv2.LINE_AA)
            # Level 3 Change: Bullet point update
            cv2.putText(frame, "- Types of Learning: Supervised, Unsupervised", (80, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.8, text_color, 2, cv2.LINE_AA)
            
        elif 6.0 <= sec < 9.0:
            # Slide 2: Supervised Learning (Slide Change)
            cv2.putText(frame, "Slide 2: Supervised Learning", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.0, text_color, 2, cv2.LINE_AA)
            cv2.putText(frame, "- Regression & Classification", (80, 180), cv2.FONT_HERSHEY_SIMPLEX, 0.8, text_color, 2, cv2.LINE_AA)
            # Draw empty graph grid (axes)
            cv2.line(frame, (150, 480), (550, 480), text_color, 2)  # X axis
            cv2.line(frame, (150, 480), (150, 280), text_color, 2)  # Y axis
            
        elif 9.0 <= sec < 12.0:
            # Slide 2: Graph update
            cv2.putText(frame, "Slide 2: Supervised Learning", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.0, text_color, 2, cv2.LINE_AA)
            cv2.putText(frame, "- Regression & Classification", (80, 180), cv2.FONT_HERSHEY_SIMPLEX, 0.8, text_color, 2, cv2.LINE_AA)
            # Draw graph axes
            cv2.line(frame, (150, 480), (550, 480), text_color, 2)
            cv2.line(frame, (150, 480), (150, 280), text_color, 2)
            # Level 2 Change: Draw a line curve representing data
            cv2.line(frame, (150, 450), (350, 350), accent_color, 3)
            cv2.line(frame, (350, 350), (550, 300), accent_color, 3)
            
        else:
            # Slide 3: Conclusion (Slide Change)
            cv2.putText(frame, "Slide 3: Conclusion", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.0, text_color, 2, cv2.LINE_AA)
            cv2.putText(frame, "Thank you for attending!", (150, 300), cv2.FONT_HERSHEY_SIMPLEX, 1.0, accent_color, 2, cv2.LINE_AA)

        # Simulating a speaker webcam at bottom-right (from seconds 10 to 15, i.e., during Slide 2 end & Slide 3)
        if sec >= 10.0:
            # Draw webcam outline in bottom right corner: height 450-580, width 600-780 (normalized: ~0.75-0.96 height, ~0.75-0.97 width)
            cv2.rectangle(frame, (600, 450), (780, 580), webcam_bg, -1)
            cv2.rectangle(frame, (600, 450), (780, 580), text_color, 2)
            # Draw a moving presenter head (circle)
            head_offset = int(10 * np.sin(sec * 4)) # moves left/right
            cv2.circle(frame, (690 + head_offset, 510), 25, (100, 100, 240), -1)
            cv2.putText(frame, "Webcam", (630, 570), cv2.FONT_HERSHEY_SIMPLEX, 0.5, text_color, 1, cv2.LINE_AA)

        out.write(frame)

    out.release()
    print(f"Mock lecture video created successfully at: {video_path}")

if __name__ == "__main__":
    create_mock_lecture("input/mock_lecture.mp4")
