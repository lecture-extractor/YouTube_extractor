import os
import re
import logging
import subprocess
from typing import Tuple, Generator, Callable, Optional
import yt_dlp
import numpy as np
from services.frame_extractor import VideoMetadata

logger = logging.getLogger("youtube_stream")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    import os
    os.makedirs("logs", exist_ok=True)
    file_handler = logging.FileHandler(os.path.join("logs", "youtube_stream.log"), mode="w", encoding="utf-8")
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)


class YouTubeStreamResolver:
    """Helper service to extract direct stream URLs and stream video frames directly via FFmpeg pipes."""

    @staticmethod
    def is_youtube_url(url: str) -> bool:
        """Determines if a given URL is a YouTube address."""
        if not url:
            return False
        url_lower = url.lower().strip()
        domains = ["youtube.com", "youtu.be", "youtube-nocookie.com"]
        return any(d in url_lower for d in domains)

    @staticmethod
    def extract_video_id(url: str) -> str:
        """Extracts the YouTube 11-character video ID from a URL."""
        match = re.search(r"(?:v=|\/v\/|embed\/|youtu\.be\/|\/shorts\/|^)([a-zA-Z0-9_-]{11})", url)
        return match.group(1) if match else "unknown"

    @staticmethod
    def get_video_metadata(youtube_url: str) -> dict:
        """
        Extracts video metadata including title, duration, dimensions, stream URL, etc.
        Without downloading the full video.
        """
        if not YouTubeStreamResolver.is_youtube_url(youtube_url):
            raise ValueError("Invalid YouTube URL. Please check the address and try again.")

        logger.info(f"Extracting YouTube metadata for: {youtube_url}")
        
        ydl_opts = {
            'format': 'best[height<=480][ext=mp4]/bestvideo[height<=480]+bestaudio/best[ext=mp4]/best',
            'quiet': True,
            'no_warnings': True,
            'skip_download': True,
            'extractor_args': {'youtube': {'player_client': ['android']}}
        }
        
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(youtube_url, download=False)
                
                video_id = info.get('id') or YouTubeStreamResolver.extract_video_id(youtube_url)
                title = info.get('title', 'YouTube Video')
                duration = info.get('duration', 0.0)
                thumbnail = info.get('thumbnail', '')
                stream_url = info.get('url')
                
                width = info.get('width')
                height = info.get('height')
                fps = info.get('fps')
                
                if not width or not height:
                    width = 854
                    height = 480
                if fps is None or fps <= 0:
                    fps = 30.0
                    
                if not stream_url:
                    raise ValueError("Could not extract direct stream URL.")
                
                duration_seconds = float(duration) if duration is not None else 0.0
                
                return {
                    'video_id': video_id,
                    'title': title,
                    'duration': duration_seconds,
                    'thumbnail': thumbnail,
                    'stream_url': stream_url,
                    'width': int(width),
                    'height': int(height),
                    'fps': float(fps),
                    'mode': "FFmpeg Stream Processing"
                }
        except Exception as e:
            err_msg = str(e)
            logger.error(f"Failed to extract YouTube metadata for {youtube_url}: {err_msg}", exc_info=True)
            if "private" in err_msg.lower():
                raise ValueError("This YouTube video is private and cannot be processed.") from e
            elif "confirm your age" in err_msg.lower() or "age-gated" in err_msg.lower() or "sign in" in err_msg.lower():
                raise ValueError("This YouTube video is age-restricted and requires authentication.") from e
            elif "not available" in err_msg.lower() or "removed" in err_msg.lower() or "does not exist" in err_msg.lower():
                raise ValueError("This YouTube video is unavailable or has been removed.") from e
            else:
                raise ValueError(f"Failed to extract YouTube video metadata: {err_msg}") from e

    @staticmethod
    def ffmpeg_stream_processor(stream_url: str, width: int, height: int, fps: float, extraction_interval: float) -> Generator[Tuple[int, float, np.ndarray], None, None]:
        """
        Decodes video stream using FFmpeg and yields frames at specified intervals via standard output pipe.
        """
        logger.info(f"Initializing FFmpeg stream processor for {stream_url}")
        
        try:
            subprocess.run(["ffmpeg", "-version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        except Exception as e:
            raise RuntimeError("FFmpeg is not installed or not found in system PATH. Streaming mode requires FFmpeg.") from e

        if fps is None or fps <= 0:
            fps = 30.0
        if extraction_interval is None or extraction_interval <= 0:
            extraction_interval = 2.0

        frame_step = max(1, int(round(fps * extraction_interval)))
        frame_size = width * height * 3
        
        cmd = [
            'ffmpeg',
            '-y',
            '-loglevel', 'error',
            '-i', stream_url,
            '-s', f"{width}x{height}",
            '-f', 'image2pipe',
            '-pix_fmt', 'bgr24',
            '-vcodec', 'rawvideo',
            '-'
        ]
        
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=10**8)
        
        frame_idx = 0
        try:
            while True:
                raw_frame = process.stdout.read(frame_size)
                if len(raw_frame) < frame_size:
                    break
                    
                frame = np.frombuffer(raw_frame, dtype=np.uint8).reshape((height, width, 3))
                fps_val = fps if (fps is not None and fps > 0) else 30.0
                timestamp_seconds = frame_idx / fps_val
                yield frame_idx, timestamp_seconds, frame
                
                if frame_step > 1:
                    skip_bytes = (frame_step - 1) * frame_size
                    discarded = process.stdout.read(skip_bytes)
                    if len(discarded) < skip_bytes:
                        break
                        
                frame_idx += frame_step
        except Exception as e:
            logger.error(f"Error reading frames from FFmpeg pipe: {e}", exc_info=True)
            raise ValueError(f"FFmpeg stream pipe error: {e}") from e
        finally:
            process.stdout.close()
            process.terminate()
            process.wait()
            logger.info("FFmpeg stream processor terminated.")

    @staticmethod
    def process_youtube_video(youtube_url: str, interval: Optional[float] = None) -> Tuple[VideoMetadata, Generator[Tuple[int, float, np.ndarray], None, None], Callable[[], None]]:
        """
        Orchestrates YouTube processing: always uses FFmpeg stream pipe for streaming-first performance.
        """
        meta_dict = YouTubeStreamResolver.get_video_metadata(youtube_url)
        duration = meta_dict['duration']
        stream_url = meta_dict['stream_url']
        width = meta_dict['width']
        height = meta_dict['height']
        fps = meta_dict['fps']
        title = meta_dict.get('title', 'YouTube Video')
        
        # Calculate adaptive interval if None
        if duration is None:
            duration = 0.0
        if fps is None or fps <= 0:
            fps = 30.0

        if interval is None:
            if duration <= 600:
                interval = 2.0
            elif duration <= 1800:
                interval = 3.0
            elif duration <= 3600:
                interval = 4.0
            else:
                interval = 5.0
            logger.info(f"Adaptive YouTube frame sampling configured interval: {interval}s based on duration {duration:.1f}s")

        if interval is None or interval <= 0:
            interval = 2.0

        duration_val = duration if duration is not None else 0.0
        fps_val = fps if (fps is not None and fps > 0) else 30.0
        interval_val = interval if (interval is not None and interval > 0) else 2.0
        total_frames = int(duration_val * fps_val)
        candidate_count = max(1, int(duration_val / interval_val))
        estimated_processing_time = candidate_count / 10.0
        
        metadata = VideoMetadata(
            video_path=youtube_url,
            duration_seconds=duration,
            width=width,
            height=height,
            fps=fps,
            total_frames=total_frames,
            estimated_processing_time_seconds=estimated_processing_time,
            title=title
        )
        
        frame_gen = YouTubeStreamResolver.ffmpeg_stream_processor(
            stream_url=stream_url,
            width=width,
            height=height,
            fps=fps,
            extraction_interval=interval
        )
        
        cleanup_fn = lambda: None
        return metadata, frame_gen, cleanup_fn
