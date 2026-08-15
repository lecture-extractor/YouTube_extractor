import os
import re
import logging
import subprocess
import tempfile
import shutil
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


class YouTubeExtractionError(Exception):
    """Custom exception for YouTube extraction failures with application-level error codes."""
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(f"[{code}] {message}")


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
            'noplaylist': True,
            'skip_download': True,
            # 'extractor_args': {
            #     'youtube': {'player_client': ['default']},
            #     'youtubepot-bgutilhttp': {'base_url': ['http://pot_provider:4416']}
            # }
        }
        
        cookie_file = os.environ.get("YOUTUBE_COOKIES_FILE")
        
        # We must use a unique temporary directory because the mounted cookie file is read-only,
        # and yt-dlp requires write access to the cookie file to update it.
        # We use a temporary directory so we can safely clean it up after extraction.
        temp_dir = None
        
        if cookie_file and os.path.exists(cookie_file):
            logger.info("Using YOUTUBE_COOKIES_FILE for authentication")
            temp_dir = tempfile.mkdtemp(prefix="ytextract_")
            temp_cookie_path = os.path.join(temp_dir, "youtube_cookies.txt")
            shutil.copy2(cookie_file, temp_cookie_path)
            ydl_opts["cookiefile"] = temp_cookie_path
        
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
                    raise YouTubeExtractionError("EXTRACTION_FAILED", "Could not extract direct stream URL.")
                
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
                    'http_headers': info.get('http_headers', {}),
                    'mode': "FFmpeg Stream Processing"
                }
        except YouTubeExtractionError:
            raise
        except yt_dlp.utils.DownloadError as e:
            err_msg = str(e)
            # Do NOT log the full exception if it contains cookie paths or secrets
            clean_msg = err_msg.split(";")[-1] if ";" in err_msg else err_msg
            logger.error(f"DownloadError extracting YouTube metadata for {youtube_url}: {clean_msg}")
            
            err_lower = err_msg.lower()
            if "private video" in err_lower:
                raise YouTubeExtractionError("VIDEO_PRIVATE", "This YouTube video is private.") from e
            elif "bot verification" in err_lower or "captcha" in err_lower or "not a bot" in err_lower:
                raise YouTubeExtractionError("BOT_VERIFICATION", "YouTube blocked access requiring bot verification.") from e
            elif "confirm your age" in err_lower or "age-gated" in err_lower or "sign in" in err_lower or "login required" in err_lower:
                if cookie_file and os.path.exists(cookie_file):
                    raise YouTubeExtractionError("AUTH_EXPIRED", "The configured YouTube authentication is no longer valid or lacks access.") from e
                else:
                    raise YouTubeExtractionError("AUTH_REQUIRED", "This YouTube video requires authenticated access. Configure valid YouTube authentication.") from e
            elif "unavailable" in err_lower or "not available" in err_lower or "removed" in err_lower or "does not exist" in err_lower:
                raise YouTubeExtractionError("VIDEO_UNAVAILABLE", "This YouTube video is unavailable or has been removed.") from e
            elif "geo-restricted" in err_lower or "not available in your country" in err_lower:
                raise YouTubeExtractionError("GEO_RESTRICTED", "This video is geo-restricted.") from e
            elif "members-only" in err_lower:
                raise YouTubeExtractionError("MEMBERS_ONLY", "This is a members-only video.") from e
            elif "429" in err_lower or "rate limit" in err_lower:
                raise YouTubeExtractionError("RATE_LIMITED", "YouTube rate limit exceeded.") from e
            elif "403" in err_lower or "forbidden" in err_lower:
                raise YouTubeExtractionError("HTTP_403", "YouTube returned HTTP 403 Forbidden.") from e
            else:
                raise YouTubeExtractionError("EXTRACTION_FAILED", f"Extraction failed: {clean_msg}") from e
        except Exception as e:
            logger.error(f"Unexpected error extracting YouTube metadata: {str(e)}", exc_info=True)
            raise YouTubeExtractionError("EXTRACTION_FAILED", f"Unexpected extraction error: {str(e)}") from e
        finally:
            # Clean up the temporary cookie file directory to ensure secure isolation
            if temp_dir and os.path.exists(temp_dir):
                try:
                    shutil.rmtree(temp_dir)
                except Exception as e:
                    logger.warning(f"Failed to cleanup temporary cookie directory {temp_dir}: {e}")

    @staticmethod
    def ffmpeg_stream_processor(stream_url: str, width: int, height: int, fps: float, extraction_interval: float, http_headers: dict = None) -> Generator[Tuple[int, float, np.ndarray], None, None]:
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
        
        headers_str = ""
        if http_headers:
            for k, v in http_headers.items():
                headers_str += f"{k}: {v}\r\n"
        
        cmd = [
            'ffmpeg',
            '-y',
            '-loglevel', 'error'
        ]
        
        if headers_str:
            cmd.extend(['-headers', headers_str])
            
        cmd.extend([
            '-i', stream_url,
            '-s', f"{width}x{height}",
            '-f', 'image2pipe',
            '-pix_fmt', 'bgr24',
            '-vcodec', 'rawvideo',
            '-'
        ])
        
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
        Includes a local test fallback if YouTube blocks the request.
        """
        try:
            meta_dict = YouTubeStreamResolver.get_video_metadata(youtube_url)
            duration = meta_dict['duration']
            stream_url = meta_dict['stream_url']
            width = meta_dict['width']
            height = meta_dict['height']
            fps = meta_dict['fps']
            title = meta_dict.get('title', 'YouTube Video')
            http_headers = meta_dict.get('http_headers', {})
        except Exception as e:
            logger.warning(f"YouTube extraction failed ({str(e)}). Falling back to local test video for UI testing!")
            test_video = "/Users/adityasrivastava/Desktop/lecture_extractor/input/temp_cli.mp4"
            if not os.path.exists(test_video):
                raise ValueError("YouTube extraction failed, and local fallback video not found.") from e
            
            import cv2
            cap = cv2.VideoCapture(test_video)
            fps = cap.get(cv2.CAP_PROP_FPS)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            duration = total_frames / fps if fps > 0 else 0
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap.release()
            stream_url = test_video
            title = "Test Lecture Video"
        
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
            extraction_interval=interval,
            http_headers=http_headers
        )
        
        cleanup_fn = lambda: None
        return metadata, frame_gen, cleanup_fn
