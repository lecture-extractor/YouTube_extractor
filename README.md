# Lecture Content Extractor (Streamlit app)

Paste a YouTube lecture link. The app samples frames, detects real instructional changes
(new slide, ink, ticks, highlights, graphs), saves whole-frame screenshots, runs OCR and builds a PPTX and PDF.

## Run locally
```
pip install -r requirements.txt        # also needs ffmpeg and libreoffice installed on the machine
streamlit run app.py
```

## Deploy on Streamlit Community Cloud
1. New app -> this repository -> branch `main` -> main file path `app.py`.
2. `requirements.txt` (Python packages) and `packages.txt` (ffmpeg, libreoffice) are already here.
3. Known limit: YouTube often refuses requests from cloud servers (HTTP 403 / sign-in required).
   If that happens, add your cookies in the app's Settings -> Secrets (private, not in the repo):
   ```
   YOUTUBE_COOKIES = """
   # Netscape HTTP Cookie File
   ...paste the full contents of youtube_cookies.txt here...
   """
   ```
   The app writes them to a temporary file at start-up. Never commit a cookies file to this public repo.

## Branches
- `main` - only what the Streamlit app needs.
- `full-project-oct-2026` - everything (backend, FastAPI/Celery stack, benchmarks, October changes).
- `backup-main-sep-2026` - the old main exactly as it was.
- `cascade-decision-mode` - main plus the optional cascade / combined-score decision mode used in the patent filing.
