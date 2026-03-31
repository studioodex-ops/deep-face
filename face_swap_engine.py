"""
Deep learning face swap engine using InsightFace + inswapper_128.onnx
Same quality as Deep-Live-Cam / Roop — 100% free, no API needed.
"""

import cv2
import numpy as np
import os
import subprocess
import threading

# ── model paths ────────────────────────────────────────────────────────────────
MODEL_DIR = os.path.join(os.path.dirname(__file__), "models")
INSWAPPER_PATH = os.path.join(MODEL_DIR, "inswapper_128.onnx")

# ── lazy-loaded singletons ─────────────────────────────────────────────────────
_analyser = None
_swapper = None
_lock = threading.Lock()


def _get_analyser():
    global _analyser
    if _analyser is None:
        import insightface
        from insightface.app import FaceAnalysis
        a = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
        a.prepare(ctx_id=0, det_size=(640, 640))
        _analyser = a
    return _analyser


def _get_swapper():
    global _swapper
    if _swapper is None:
        import insightface
        _swapper = insightface.model_zoo.get_model(
            INSWAPPER_PATH,
            providers=["CPUExecutionProvider"]
        )
    return _swapper


# ── public API ─────────────────────────────────────────────────────────────────

def model_ready():
    return os.path.exists(INSWAPPER_PATH) and os.path.getsize(INSWAPPER_PATH) > 1_000_000


def get_reference_face(image_path):
    """Return the best InsightFace face object from the reference image."""
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError("Cannot read reference image.")
    analyser = _get_analyser()
    faces = analyser.get(img)
    if not faces:
        raise ValueError("No face detected in reference image. Use a clear frontal photo.")
    faces = sorted(faces, key=lambda f: f.bbox[2] * f.bbox[3], reverse=True)
    return faces[0]


def swap_face_in_frame(frame, ref_face, analyser, swapper):
    """Swap all faces in a frame with ref_face. Returns modified frame."""
    faces = analyser.get(frame)
    if not faces:
        return frame
    result = frame.copy()
    for face in faces:
        result = swapper.get(result, face, ref_face, paste_back=True)
    return result


def get_video_info(video_path):
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total / fps if fps > 0 else 0
    cap.release()
    return fps, w, h, total, duration


def get_video_duration(video_path):
    _, _, _, _, dur = get_video_info(video_path)
    return dur


def process_chunk(ref_image_path, video_path, out_path, start_sec, duration_sec, progress_cb=None):
    """
    Extract [start_sec, start_sec+duration_sec] from video_path,
    apply AI face swap using ref_image_path, encode to out_path.
    """
    # trim with ffmpeg (fast, no re-encode)
    trimmed = out_path + "_trim.mp4"
    subprocess.run([
        "ffmpeg", "-y",
        "-ss", str(start_sec), "-i", video_path,
        "-t", str(duration_sec),
        "-c", "copy", trimmed
    ], check=True, capture_output=True)

    fps, fw, fh, total_frames, _ = get_video_info(trimmed)
    if total_frames == 0:
        total_frames = int(duration_sec * fps)

    raw_out = out_path + "_raw.avi"
    fourcc = cv2.VideoWriter_fourcc(*"XVID")
    writer = cv2.VideoWriter(raw_out, fourcc, fps, (fw, fh))

    analyser = _get_analyser()
    swapper = _get_swapper()
    ref_face = get_reference_face(ref_image_path)

    cap = cv2.VideoCapture(trimmed)
    idx = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        frame = swap_face_in_frame(frame, ref_face, analyser, swapper)
        writer.write(frame)
        idx += 1
        if progress_cb and total_frames > 0:
            progress_cb(idx / total_frames)

    cap.release()
    writer.release()

    # re-encode + mix original audio back in
    subprocess.run([
        "ffmpeg", "-y",
        "-i", raw_out,
        "-i", trimmed,
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-c:a", "aac", "-map", "0:v:0", "-map", "1:a?",
        out_path
    ], check=True, capture_output=True)

    os.remove(raw_out)
    os.remove(trimmed)
    return out_path


def combine_videos(video_paths, final_path):
    list_file = final_path + "_list.txt"
    with open(list_file, "w") as f:
        for p in video_paths:
            f.write(f"file '{os.path.abspath(p)}'\n")
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", list_file,
        "-c", "copy", final_path
    ], check=True, capture_output=True)
    os.remove(list_file)
    return final_path
