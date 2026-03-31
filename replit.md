# Face Swap Video Studio

## Overview

A **100% free**, local face-swap video studio. Upload a reference image (your face) and a motion video — the system replaces the face in the video with yours, processing in chunks so you can build arbitrarily long videos.

No API keys, no GPU required, no payments.

## Architecture

### Web Server
- **Framework**: Flask (Python 3.11)
- **Port**: 5000
- **Threading**: Each job runs in a background thread; frontend polls for status

### Face Swap Engine (`face_swap_engine.py`)
- **Face Detection**: MediaPipe FaceMesh (468 landmarks, CPU-based)
- **Face Warping**: OpenCV `findHomography` + `warpPerspective`
- **Color Correction**: Mean color matching per channel
- **Blending**: OpenCV `seamlessClone` (Poisson blending)
- **Video I/O**: OpenCV VideoCapture/VideoWriter + ffmpeg
- **Chunking**: ffmpeg trim → process → re-encode per chunk
- **Combining**: ffmpeg concat demuxer

## Key Files

- `app.py` — Flask web server, job management, API endpoints, HTML UI
- `face_swap_engine.py` — Core face swap processing engine
- `Deep-Live-Cam/` — Original Deep-Live-Cam desktop app (reference)
- `jobs/` — Runtime directory for uploaded files and processed video chunks

## API Endpoints

- `POST /api/start` — Upload files, start processing job
- `GET /api/job/<id>` — Poll job status (progress, chunks, messages)
- `GET /download/chunk/<id>/<n>` — Download individual chunk
- `GET /download/final/<id>` — Download combined final video

## Dependencies

- Python 3.11
- Flask, gunicorn
- opencv-python-headless
- mediapipe
- numpy, Pillow
- ffmpeg (system, installed via Nix)

## How It Works

1. User uploads reference image (face source) + motion video
2. Video is split into chunks (10/20/30 sec)
3. For each chunk:
   - MediaPipe detects face landmarks in reference image
   - Each video frame: detect face, compute homography, warp reference face, seamless blend
   - Chunk re-encoded to MP4
4. All chunks combined into final MP4
5. Each chunk downloadable individually; final combined video downloadable
