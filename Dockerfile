# Dockerfile - Application Containerization

FROM python:3.11-slim

# Prevent Python from writing .pyc files and buffer outputs
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Install system dependencies required for graphics/OpenCV, video streams, and PDF conversion (LibreOffice)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libgl1 \
    libglib2.0-0 \
    ffmpeg \
    libreoffice \
    curl \
    unzip \
    && rm -rf /var/lib/apt/lists/*

# --- JS runtime for yt-dlp's JavaScript Challenge Solver (JSC/EJS) ---
# yt-dlp recommends Deno >= 2.0 as the JS runtime for solving YouTube
# player challenges.
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl unzip ca-certificates \
    && curl -fsSL https://deno.land/install.sh | DENO_INSTALL=/usr/local sh -s -- \
    && ln -sf /usr/local/bin/deno /usr/bin/deno \
    && deno --version \
    && apt-get purge -y curl unzip \
    && rm -rf /var/lib/apt/lists/*

# EJS challenge-solver package
RUN pip install --no-cache-dir "yt-dlp-ejs>=0.8.0"

WORKDIR /app

# Copy and install python dependencies
COPY requirements.txt /app/
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy global yt-dlp configuration
COPY yt-dlp.conf /etc/yt-dlp.conf

# Copy project files
COPY . /app/

# Ensure entrypoint is executable
RUN chmod +x /app/entrypoint.sh

# Expose ports
EXPOSE 8000

# Set entrypoint and default command
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
