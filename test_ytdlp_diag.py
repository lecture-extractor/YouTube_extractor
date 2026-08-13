import os
import sys
import logging
import urllib.request
import yt_dlp
from services.youtube_stream import YouTubeStreamResolver, YouTubeExtractionError

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger("diagnostic")

def check_yt_dlp_version():
    logger.info("=== Checking yt-dlp Configuration ===")
    logger.info(f"yt-dlp version: {yt_dlp.version.__version__}")
    
    # Check if the PO token plugin is available in yt-dlp's namespace
    try:
        import yt_dlp_plugins.extractor.getpot_bgutil_http
        logger.info("bgutil-ytdlp-pot-provider plugin: INSTALLED and DISCOVERED")
    except ImportError:
        logger.error("bgutil-ytdlp-pot-provider plugin: NOT FOUND")

    # Check if yt-dlp-ejs is available
    try:
        import yt_dlp_ejs
        logger.info("yt-dlp-ejs package: INSTALLED and DISCOVERED")
    except ImportError:
        logger.error("yt-dlp-ejs package: NOT FOUND")

    # Check for Deno runtime
    import subprocess
    try:
        result = subprocess.run(["deno", "--version"], capture_output=True, text=True, check=True)
        version = result.stdout.splitlines()[0] if result.stdout else "Unknown"
        logger.info(f"JS Runtime (Deno): FOUND ({version})")
    except Exception as e:
        logger.error(f"JS Runtime (Deno): NOT FOUND or FAILING ({e})")

def check_pot_provider_connectivity():
    logger.info("\n=== Checking PO Token Provider Connectivity ===")
    provider_url = "http://localhost:4416/" # Localhost for diagnostic, docker uses pot_provider:4416
    try:
        req = urllib.request.Request(provider_url)
        response = urllib.request.urlopen(req, timeout=2)
        logger.info(f"PO Token Provider ({provider_url}): CONNECTED (HTTP {response.getcode()})")
    except Exception as e:
        logger.warning(f"PO Token Provider ({provider_url}): UNAVAILABLE ({e})")
        logger.info("Note: The provider is typically only available inside the Docker network at 'pot_provider:4416'")

def test_cookie_handling():
    logger.info("\n=== Checking Cookie Handling ===")
    cookie_file = os.environ.get("YOUTUBE_COOKIES_FILE", "/app/youtube_cookies.txt")
    if os.path.exists(cookie_file):
        logger.info(f"Cookie file '{cookie_file}' FOUND")
    else:
        logger.warning(f"Cookie file '{cookie_file}' NOT FOUND. Authenticated extractions will fail.")

def test_normal_extraction():
    logger.info("\n=== Testing Normal Video Extraction ===")
    url = "https://www.youtube.com/watch?v=jNQXAC9IVRw" # Me at the zoo
    try:
        res = YouTubeStreamResolver.get_video_metadata(url)
        logger.info(f"SUCCESS: Extracted '{res['title']}' (ID: {res['video_id']})")
    except YouTubeExtractionError as e:
        logger.error(f"FAILED [{e.code}]: {e.message}")
    except Exception as e:
        logger.error(f"UNEXPECTED ERROR: {e}")

def test_restricted_extraction():
    logger.info("\n=== Testing Age-Restricted/Bot-Checked Video Extraction ===")
    url = "https://www.youtube.com/watch?v=eRsGyueVLvQ" # Known restricted/bot-checked video
    try:
        res = YouTubeStreamResolver.get_video_metadata(url)
        logger.info(f"SUCCESS: Extracted restricted video '{res['title']}' (Cookies/Tokens work!)")
    except YouTubeExtractionError as e:
        logger.warning(f"CAUGHT EXPECTED RESTRICTION [{e.code}]: {e.message}")
        if e.code == "BOT_VERIFICATION":
            logger.info("-> YouTube requested bot verification. PO Token provider is needed or failing.")
        elif e.code == "AUTH_EXPIRED":
            logger.info("-> Cookies are expired or lack access to this video.")
        elif e.code == "AUTH_REQUIRED":
            logger.info("-> Cookies are missing, authentication is required.")
    except Exception as e:
        logger.error(f"UNEXPECTED ERROR: {e}")

if __name__ == "__main__":
    logger.info("Starting yt-dlp Diagnostic Tool...\n")
    check_yt_dlp_version()
    check_pot_provider_connectivity()
    test_cookie_handling()
    test_normal_extraction()
    test_restricted_extraction()
    logger.info("\nDiagnostic complete.")
