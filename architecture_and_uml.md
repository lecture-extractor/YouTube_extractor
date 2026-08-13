# Lecture Video Extractor - Architecture & UML Documentation

This document provides a comprehensive overview of the system architecture, user flow, class structure, and execution sequence for the Lecture Extractor application using UML 2.0 and Mermaid diagrams.

---

## 1. High-Level System Architecture

The application is deployed using Docker Compose with an Nginx reverse proxy routing traffic to a FastAPI backend. Heavy processing is offloaded to a Celery worker using Redis as a message broker, with persistent data stored in PostgreSQL.

```mermaid
graph TD
    subgraph Public Internet
        User((Web Browser))
    end

    subgraph EC2 Instance Docker Network
        Nginx[Nginx Reverse Proxy\n:80]
        FastAPI[FastAPI Backend\n:8000]
        Worker[Celery Worker\nVideo & OCR Processing]
        
        Redis[(Redis\nBroker/Cache\n:6379)]
        DB[(PostgreSQL\nDatabase\n:5432)]
        
        Frontend[Static HTML/JS\nfrontend/]
    end
    
    subgraph External Services
        YouTube[YouTube Data / Video Stream]
    end

    User -->|HTTP GET / POST| Nginx
    Nginx -->|Serves Static Files| Frontend
    Nginx -->|Reverse Proxy /api/| FastAPI
    
    FastAPI -->|Queues Tasks| Redis
    FastAPI -->|Reads/Writes Jobs| DB
    
    Worker -->|Consumes Tasks| Redis
    Worker -->|Updates Job Status| DB
    Worker -->|Downloads Video| YouTube
```

---

## 2. User Flow & Use Case Diagram

The primary user interaction workflow from submitting a YouTube URL to downloading the final generated documents.

```mermaid
flowchart TD
    Start([User visits Website]) --> EnterURL[Enter YouTube URL]
    EnterURL --> ClickSubmit[Click 'Extract Lecture']
    
    ClickSubmit --> API_CreateJob[/POST /api/jobs/]
    API_CreateJob --> JobCreated{Job Created?}
    
    JobCreated -->|Yes| PollStatus[Frontend polls /api/jobs/{id}/status]
    JobCreated -->|No| ShowError[Show Error Notification]
    
    PollStatus --> WorkerProcessing[[Celery Worker Processing]]
    
    WorkerProcessing --> Step1[1. Download / Stream Video]
    Step1 --> Step2[2. Parallel Frame Preprocessing]
    Step2 --> Step3[3. Change Detection & Classification]
    Step3 --> Step4[4. OCR & Duplicate Filtering]
    Step4 --> Step5[5. PPTX / PDF Generation]
    
    Step5 --> WorkerFinish[Task Complete]
    WorkerFinish --> PollComplete{Status == COMPLETED?}
    
    PollStatus --> PollComplete
    
    PollComplete -->|Yes| ShowDownloads[Display PPTX/PDF Download Buttons]
    PollComplete -->|No| PollStatus
    
    ShowDownloads --> End([User Downloads Documents])
```

---

## 3. UML Class Diagram (Python Services)

This diagram outlines the core structural components and classes within the `services/` module responsible for the CV and AI extraction logic.

```mermaid
classDiagram
    class YouTubeStreamResolver {
        +is_youtube_url(url: str) bool
        +get_video_metadata(url: str) dict
        +process_youtube_video(url: str, interval: float) tuple
        -ffmpeg_stream_processor() Generator
    }

    class FrameExtractor {
        -video_path: str
        -extraction_interval: float
        +validate_video() None
        +get_metadata() VideoMetadata
        +extract_frames() Generator
    }

    class ParallelFramePreprocessor {
        -frame_generator: Generator
        -detector: SlideDetector
        -max_workers: int
        +start() None
        +get_preprocessed_frames() Generator
        -_preprocess_frame() dict
    }

    class SlideDetector {
        -sensitivity: str
        +compute_educational_score(frame: ndarray) float
        +is_presenter_only_scene(frame: ndarray) bool
        +analyze_change(prev: ndarray, curr: ndarray) dict
        +analyze_change_precomputed(prev: dict, curr: dict) dict
        -compute_ssim(img1, img2) float
        -compute_image_hash_diff(img1, img2) float
    }

    class ChangeClassifier {
        +classify(curr_gray, prev_gray, mask) tuple
        -_classify_roi(diff_roi) str
    }

    class OCRService {
        -languages: list
        -engine: str
        +process_slides_parallel(slides_dir, metadata, max_workers) bool
        +sort_ocr_results(results) list
    }

    YouTubeStreamResolver --> FrameExtractor : Uses for standard MP4
    ParallelFramePreprocessor --> SlideDetector : Uses for async metrics
    SlideDetector --> ChangeClassifier : Delegates region classification
    
    note for SlideDetector "Core CV Engine: SSIM, dhash, Edge Density"
    note for OCRService "Post-hoc duplicate filtering & Text Extraction"
```

---

## 4. Execution Sequence Diagram

The chronological sequence of operations during a typical Video Extraction job inside the Celery Worker.

```mermaid
sequenceDiagram
    actor CeleryWorker as Worker Process
    participant YT as YouTubeStreamResolver
    participant PFP as ParallelFramePreprocessor
    participant SD as SlideDetector
    participant CC as ChangeClassifier
    participant OCR as OCRService
    participant PPT as PPTGenerator
    
    CeleryWorker->>YT: process_youtube_video(url)
    YT-->>CeleryWorker: stream_generator
    
    CeleryWorker->>PFP: start(stream_generator)
    loop Every Frame (Parallel)
        PFP->>SD: compute_educational_score()
        SD-->>PFP: gray, hash, edge_mask
    end
    
    loop Sequential Analysis
        CeleryWorker->>PFP: get_preprocessed_frames()
        PFP-->>CeleryWorker: prev_frame, curr_frame
        
        CeleryWorker->>SD: analyze_change_precomputed(prev, curr)
        SD->>SD: compute SSIM & diff
        
        alt Change Detected
            SD->>CC: classify(diff, masks)
            CC-->>SD: change_type (e.g., 'new_slide')
            SD-->>CeleryWorker: result
            CeleryWorker->>CeleryWorker: Save slide image & metadata
        end
    end
    
    CeleryWorker->>OCR: process_slides_parallel(slides_dir)
    OCR->>OCR: Run EasyOCR / PaddleOCR
    OCR->>OCR: Filter visually duplicate slides
    OCR-->>CeleryWorker: filtered_metadata.json
    
    CeleryWorker->>PPT: generate_presentation()
    PPT-->>CeleryWorker: lecture_presentation.pptx
    
    CeleryWorker->>CeleryWorker: Generate PDF using LibreOffice
    CeleryWorker-->>CeleryWorker: Mark Task COMPLETE
```
