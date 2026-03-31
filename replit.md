# Deep-Face / Deep-Live-Cam

## Project Overview

This is a wrapper/distribution for [Deep-Live-Cam](https://github.com/hacksider/Deep-Live-Cam), a real-time AI face swapping desktop application. The repository includes:

- `Deep-Live-Cam/`: The core application (populated from upstream GitHub repo)
- `*.bat`: Windows installation scripts for setting up InsightFace and dependencies
- `insightface.whl`: Pre-built InsightFace wheel for Windows
- `app.py`: Flask web server serving a project information page (Replit-compatible)

## Architecture

### Web Server (Replit environment)
- **Framework**: Flask (Python)
- **Port**: 5000
- **Purpose**: Since Deep-Live-Cam is a desktop GUI app requiring GPU + camera, the web server provides an informational page about the project and how to run it locally.

### Deep-Live-Cam (Desktop Application)
- **Language**: Python
- **UI**: Tkinter / CustomTkinter
- **Core libraries**: InsightFace, ONNX Runtime, OpenCV, TensorFlow
- **Execution**: Requires local machine with GPU (CUDA or DirectML) and webcam

## Running in Replit

The workflow `Start application` runs `python app.py` on port 5000, serving the project info page.

## Running Locally (Outside Replit)

1. Clone this repo and initialize the `Deep-Live-Cam` submodule, or clone upstream directly:
   ```
   git clone https://github.com/hacksider/Deep-Live-Cam.git
   cd Deep-Live-Cam
   pip install -r requirements.txt
   ```
2. Download AI models (see upstream README for links) and place in `models/`
3. Run: `python run.py --execution-provider cuda`

## Key Files

- `app.py` - Flask web server for Replit preview
- `Deep-Live-Cam/run.py` - Main entry point for the desktop app
- `Deep-Live-Cam/requirements.txt` - Python dependencies for the desktop app
- `Deep-Live-Cam/modules/` - Core application modules (face analysis, UI, processors)

## Dependencies

- Python 3.11
- Flask (web server)
- numpy, opencv, insightface, onnxruntime, tensorflow, customtkinter (desktop app)
