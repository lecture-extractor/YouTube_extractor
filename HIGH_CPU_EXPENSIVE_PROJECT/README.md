# AI-Powered Lecture Content Extractor (Phase 1)

A production-grade Python CLI application that processes a local MP4 educational lecture video and extracts all educationally significant visual content (slide changes, new bullet points, whiteboard writing, diagrams, equations, code updates) while minimizing duplicate frames and ignoring background noise.
Now its using URL of YouTube to extract the data from it by Frame-to-frame

This is Phase 1 of the larger **AI-Powered YouTube Lecture to PPT/PDF Converter** project.

---

## Features

- **Low-Memory Streaming Architecture**: Reads videos frame-by-frame using OpenCV generators without loading the entire video into RAM. Maintains only the current frame, previous frame, and last accepted frame in memory.
- **Combined Change-Detection Score**: Integrates four metrics to capture different scales of visual transitions:
  - **SSIM (Structural Similarity)**: Detects large layout shifts and slide transitions.
  - **Image Perceptual Hash (dhash)**: Evaluates layout/structural identity.
  - **Pixel Difference**: Detects raw intensity modifications.
  - **Text Region Edge Density (Laplacian/Sobel)**: Tracks localized additions of high-contrast lines (new bullet points, math derivations, whiteboard strokes, code lines).
- **Noise Mitigation**:
  - Exclude customizable coordinate bounding boxes (e.g. presenter webcam).
  - Mask out video player control panels (typically bottom 8% of the frame).
  - Filter out mouse cursor movements via min-changed-area thresholds.
- **Heuristic-Based Change Classifier**: Inspects change contours and pixel profiles to classify events into:
  - `new_slide`
  - `bullet_update`
  - `code_update`
  - `equation_update`
  - `whiteboard_update`
  - `graph_update`
  - `chart_update`
  - `diagram_update`
  - `content_reveal`
- **Interactive CLI & Rich Logging**: Renders real-time progress bar, extraction speeds (FPS), ETA, and counts of unique slides. Comprehensive activity details are written to `logs/app.log`.

---

## Directory Structure

```
project/
│
├── input/                      # Input video directory
├── outputs/                    # Extracted content outputs
│   ├── slides/                 # Saved slide images (chronological)
│   └── slide_metadata.json     # Chronological JSON metadata
│
├── logs/
│   └── app.log                 # Comprehensive system log
│
├── services/
│   ├── __init__.py
│   ├── frame_extractor.py      # Video validation, metadata, & streaming
│   ├── slide_detector.py       # Custom SSIM/Hash/Pixel/Edge change analyzer
│   └── change_classifier.py    # CV heuristic-based change classifier
│
├── main.py                     # CLI Orchestrator and entry point
├── requirements.txt            # System dependencies
└── README.md                   # Project documentation
```

---

## Installation

1. Ensure Python 3.8+ is installed.
2. Install the required dependencies:
   ```bash
   pip install -r requirements.txt
   ```

---

## Usage

Run the extractor by passing the path of your lecture video to `main.py`:

```bash
python main.py --video path/to/lecture.mp4
```

### CLI Options

| Argument | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `--video` | `str` | *Required* | Path to the local MP4 lecture video file. |
| `--output-dir` | `str` | `outputs` | Directory where slides and metadata will be saved. |
| `--interval` | `float` | `1.0` | Frame sampling rate in seconds. |
| `--sensitivity` | `str` | `medium` | Sensitivity level: `low`, `medium`, or `high`. |
| `--webcam-regions` | `float` | `None` | Ignore boxes: `ymin xmin ymax xmax` (normalized 0.0 - 1.0). Can declare multiple. |
| `--ignore-bottom` | `float` | `0.08` | Percentage of the bottom screen to ignore (for player controls). |
| `--ignore-top` | `float` | `0.0` | Percentage of the top screen to ignore (for header bars). |

### Examples

**Standard Run:**
```bash
python main.py --video input/lecture_01.mp4
```

**High Sensitivity Run (Captures tiny whiteboard strokes / single symbols):**
```bash
python main.py --video input/lecture_01.mp4 --sensitivity high --interval 0.5
```

**Masking out a Speaker Webcam (Located in bottom-right corner, 75% to 100% of height and width):**
```bash
python main.py --video input/lecture_01.mp4 --webcam-regions 0.75 0.75 1.0 1.0
```

---

## Metadata Output Schema

Once processing is complete, `outputs/slide_metadata.json` is generated:

```json
[
    {
        "slide_id": 1,
        "timestamp": "00:00:00",
        "change_type": "new_slide",
        "file": "slides/slide_0001.jpg"
    },
    {
        "slide_id": 2,
        "timestamp": "00:01:12",
        "change_type": "bullet_update",
        "file": "slides/slide_0002.jpg"
    },
    {
        "slide_id": 3,
        "timestamp": "00:01:45",
        "change_type": "code_update",
        "file": "slides/slide_0003.jpg"
    }
]
```

---

## Future Compatibility (Roadmap to Phase 2+)

The modular design allows seamless integration with downstream components:
1. **OCR Processing**: Integrate `EasyOCR` or `Tesseract` inside `ChangeClassifier` or post-extraction services to extract raw text, equations, and code blocks from the saved slides.
2. **AI Refinement (Gemini / OpenAI API)**: Pass the sequential slides and CV classification results to an LLM / VLM to refine classifications, generate lecture outlines, and draft slide transcripts.
3. **Document Generation**: Integrate `python-pptx` and `reportlab` to compile the saved chronological slides directly into PowerPoint slides or PDF documents.
4. **Cloud / Queue Architecture**: Wrap the main processing loop in a celery background task for asynchronous web application deployments.

---

## Production Deployment (EC2 & Docker)

The application can be securely deployed using Docker Compose and Nginx. This architecture ensures services automatically recover after system reboots, and prevents direct external access to databases.

### Architecture
- **Nginx (Port 80):** Serves the static HTML/JS frontend and reverse-proxies `/api` requests.
- **FastAPI Backend (Internal Port 8000):** Handles API requests and orchestrates jobs.
- **Celery Worker:** Background process executing video parsing and OCR tasks.
- **PostgreSQL (Internal Port 5432):** Relational database.
- **Redis (Internal Port 6379):** Message broker and cache.

### Deployment Steps
1. Configure your environment variables in `.env` (e.g., `OCR_ENGINE`, Cloudflare credentials).
2. Run the deployment script:
   ```bash
   ./deploy.sh
   ```
3. The script will automatically spin up all containers in the background (`restart: unless-stopped` is enabled).
4. Access the web interface via `http://<YOUR_EC2_PUBLIC_IP>/`.

### Authenticated YouTube Extraction (Age-Restricted & Bot-Checked Videos)
To process age-restricted or login-required YouTube videos, you must supply a valid authentication cookie file. **Do not use bypass tools; use legitimate authentication.**

1. Obtain your own authenticated YouTube cookie file from a browser/account you legitimately control (e.g., using a Netscape-format cookie export extension).
2. Place the cookie file on the EC2 host exactly at: `~/YouTube_extractor/youtube_cookies.txt`
3. Secure the file permissions:
   ```bash
   chmod 600 youtube_cookies.txt
   ```
4. The file is automatically mounted as read-only (`ro`) into the worker container by Docker Compose.
5. **Security Warnings**:
   - The file must **NEVER** be committed to GitHub (it is excluded in `.gitignore`).
   - The file must **NEVER** be uploaded to or exposed through the frontend.
   - The file must **NEVER** appear in application logs.

### YouTube PO Token Provider (Bot Verification)
Recent versions of YouTube extraction frequently request "Proof of Origin" (PO) tokens to verify that the request is not coming from a bot.
This architecture includes an internal PO Token Provider (`pot_provider`) service running inside Docker Compose.
- **Service Image:** `brainicism/bgutil-ytdlp-pot-provider:latest`
- **Networking:** It runs on internal port `4416` and is strictly isolated inside the Docker network. It is NOT exposed publicly.
- **yt-dlp Integration:** The Celery worker has the `bgutil-ytdlp-pot-provider` plugin installed and is configured to dynamically fetch PO tokens from the internal provider on every extraction attempt.

### Diagnostics & Troubleshooting
If YouTube extraction begins failing, run the diagnostic tool inside your Python environment or the worker container:
```bash
python test_ytdlp_diag.py
```
This tool validates:
- `yt-dlp` version and plugin discovery.
- Internal HTTP connectivity to the `pot_provider` service.
- The presence of the `youtube_cookies.txt` file.
- Basic YouTube metadata extraction.

**Troubleshooting Extraction Errors:**
- `BOT_VERIFICATION`: The PO Token was rejected by YouTube, or the internal provider is offline. Check `docker logs lecture_extractor_pot_provider`.
- `AUTH_EXPIRED`: The provided cookies are invalid, expired, or belong to an account lacking access to the specific video. Generate a new `youtube_cookies.txt`.
- `AUTH_REQUIRED`: The requested video requires cookies, but none were provided.
