"""
Full-body character transfer engine.
- Extracts the person (face + skin + clothes + body) from a reference image
- Transfers their full appearance into a motion video using pose-driven warping
- Preserves video background, replaces character with reference person
- Enhances face quality with InsightFace inswapper
"""

import cv2
import numpy as np
import os
import subprocess
import threading
import io

import mediapipe as mp
import scipy.interpolate as si

# ── MediaPipe Tasks setup ─────────────────────────────────────────────────────
BaseOptions        = mp.tasks.BaseOptions
PoseLandmarker     = mp.tasks.vision.PoseLandmarker
PoseLandmarkerOpts = mp.tasks.vision.PoseLandmarkerOptions
VisionRunningMode  = mp.tasks.vision.RunningMode

MODEL_DIR       = os.path.join(os.path.dirname(__file__), "models")
POSE_MODEL      = os.path.join(MODEL_DIR, "pose_landmarker.task")
INSWAPPER_PATH  = os.path.join(MODEL_DIR, "inswapper_128.onnx")

# Pose landmark indices (MediaPipe 33-point)
# Key body points used for global alignment
ALIGN_IDX = [0, 11, 12, 23, 24, 15, 16, 27, 28]
# All visible body points for TPS control
BODY_IDX = list(range(33))

_pose_opts_image  = None
_pose_opts_video  = None
_analyser_lock    = threading.Lock()
_face_analyser    = None
_face_swapper     = None


def _make_pose_options(mode):
    return PoseLandmarkerOpts(
        base_options=BaseOptions(model_asset_path=POSE_MODEL),
        running_mode=mode,
        num_poses=1,
        min_pose_detection_confidence=0.4,
        min_pose_presence_confidence=0.4,
        min_tracking_confidence=0.4,
    )


def _get_face_analyser():
    global _face_analyser
    if _face_analyser is None:
        from insightface.app import FaceAnalysis
        a = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
        a.prepare(ctx_id=0, det_size=(640, 640))
        _face_analyser = a
    return _face_analyser


def _get_face_swapper():
    global _face_swapper
    if _face_swapper is None:
        import insightface
        _face_swapper = insightface.model_zoo.get_model(
            INSWAPPER_PATH, providers=["CPUExecutionProvider"]
        )
    return _face_swapper


# ── Background removal ────────────────────────────────────────────────────────

def remove_background(image_bgr):
    """Return (person_bgr, alpha_mask) using rembg."""
    from rembg import remove
    from PIL import Image
    pil_img = Image.fromarray(cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB))
    out = remove(pil_img)  # RGBA PIL image
    out_np = np.array(out)  # H x W x 4
    alpha = out_np[:, :, 3]   # 0-255
    rgb   = out_np[:, :, :3]
    bgr   = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    return bgr, alpha


# ── Pose detection ────────────────────────────────────────────────────────────

def detect_pose_image(image_bgr):
    """Return (33, 2) pixel coords or None."""
    opts = _make_pose_options(VisionRunningMode.IMAGE)
    with PoseLandmarker.create_from_options(opts) as det:
        return _run_pose(image_bgr, det)


def _run_pose(image_bgr, detector):
    h, w = image_bgr.shape[:2]
    rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    result = detector.detect(mp_img)
    if not result.pose_landmarks:
        return None
    lm = result.pose_landmarks[0]
    pts = np.array([(lm[i].x * w, lm[i].y * h) for i in range(len(lm))],
                   dtype=np.float32)
    return pts


# ── Thin-plate spline warp ────────────────────────────────────────────────────

def tps_warp(src_image, src_pts, dst_pts, out_size, scale=0.4):
    """
    Warp src_image so that src_pts map to dst_pts using radial basis interpolation.
    Returns warped image of size out_size (w, h).
    Computes warp at `scale` resolution then upscales — much faster on CPU.
    """
    ow, oh = out_size

    # Work at reduced resolution for speed
    rw = max(1, int(ow * scale))
    rh = max(1, int(oh * scale))

    src_s = (src_pts * scale).astype(np.float32)
    dst_s = (dst_pts * scale).astype(np.float32)

    rbf_x = si.RBFInterpolator(dst_s, src_s[:, 0],
                                kernel='thin_plate_spline', smoothing=0.5)
    rbf_y = si.RBFInterpolator(dst_s, src_s[:, 1],
                                kernel='thin_plate_spline', smoothing=0.5)

    gx, gy = np.meshgrid(np.arange(rw), np.arange(rh))
    grid = np.stack([gx.ravel(), gy.ravel()], axis=1).astype(np.float32)

    map_x_small = rbf_x(grid).reshape(rh, rw).astype(np.float32)
    map_y_small = rbf_y(grid).reshape(rh, rw).astype(np.float32)

    # Scale maps back to full resolution
    map_x = cv2.resize(map_x_small, (ow, oh), interpolation=cv2.INTER_LINEAR) / scale
    map_y = cv2.resize(map_y_small, (ow, oh), interpolation=cv2.INTER_LINEAR) / scale

    # Resize source image to match expected mapping coords
    src_full = cv2.resize(src_image, (ow, oh), interpolation=cv2.INTER_LINEAR)
    warped = cv2.remap(src_full, map_x, map_y,
                       interpolation=cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return warped


# ── Per-frame transfer ────────────────────────────────────────────────────────

def transfer_frame(ref_bgr, ref_alpha, ref_pts, frame_bgr, frame_pts,
                   ref_face, face_analyser, face_swapper):
    """
    Composite the reference character onto frame_bgr using pose-driven warping.
    Then apply insightface face swap for realism.
    """
    fh, fw = frame_bgr.shape[:2]

    if ref_pts is not None and frame_pts is not None:
        # Use body landmarks as TPS control points
        # Filter to landmarks that are valid in BOTH images
        src_ctrl = ref_pts[BODY_IDX]
        dst_ctrl = frame_pts[BODY_IDX]

        # TPS warp reference person (RGBA)
        ref_rgba = np.dstack([ref_bgr, ref_alpha])
        warped_rgba = tps_warp(ref_rgba, src_ctrl, dst_ctrl, (fw, fh))
        warped_bgr  = warped_rgba[:, :, :3]
        warped_a    = warped_rgba[:, :, 3].astype(np.float32) / 255.0
    else:
        # Fallback: affine-align using face or whole body bounding box
        warped_bgr, warped_a = _affine_fallback(
            ref_bgr, ref_alpha, ref_pts, frame_pts, (fw, fh))

    # Smooth alpha edge
    warped_a = cv2.GaussianBlur(warped_a, (21, 21), 0)

    # --- composite: reference person over video background ---
    result = frame_bgr.astype(np.float32)
    ref_f  = warped_bgr.astype(np.float32)
    a3     = warped_a[:, :, np.newaxis]
    result = ref_f * a3 + result * (1.0 - a3)
    result = np.clip(result, 0, 255).astype(np.uint8)

    # --- face swap enhancement ---
    if face_swapper is not None and face_analyser is not None and ref_face is not None:
        try:
            faces = face_analyser.get(result)
            for face in faces:
                result = face_swapper.get(result, face, ref_face, paste_back=True)
        except Exception:
            pass

    return result


def _affine_fallback(ref_bgr, ref_alpha, ref_pts, frame_pts, out_wh):
    """Simple scale+translate when TPS is not possible."""
    fw, fh = out_wh
    # estimate bounding boxes
    if ref_pts is not None:
        rx1, ry1 = ref_pts.min(axis=0)
        rx2, ry2 = ref_pts.max(axis=0)
    else:
        ry1, rx1 = 0, 0
        rh, rw = ref_bgr.shape[:2]
        ry2, rx2 = rh, rw

    if frame_pts is not None:
        fx1, fy1 = frame_pts.min(axis=0)
        fx2, fy2 = frame_pts.max(axis=0)
    else:
        fy1, fx1 = 0, 0
        fy2, fx2 = fh, fw

    rw_box = max(rx2 - rx1, 1)
    rh_box = max(ry2 - ry1, 1)
    fw_box = max(fx2 - fx1, 1)
    fh_box = max(fy2 - fy1, 1)

    scale_x = fw_box / rw_box
    scale_y = fh_box / rh_box
    scale = min(scale_x, scale_y)

    src_pts = np.float32([[rx1, ry1], [rx2, ry1], [rx1, ry2]])
    new_w = rw_box * scale
    new_h = rh_box * scale
    dst_pts = np.float32([
        [fx1, fy1],
        [fx1 + new_w, fy1],
        [fx1, fy1 + new_h],
    ])
    M = cv2.getAffineTransform(src_pts, dst_pts)
    ref_rgba = np.dstack([ref_bgr, ref_alpha])
    warped = cv2.warpAffine(ref_rgba, M, (fw, fh),
                            flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT)
    return warped[:, :, :3], warped[:, :, 3].astype(np.float32) / 255.0


# ── Video utils ───────────────────────────────────────────────────────────────

def get_video_info(video_path):
    cap = cv2.VideoCapture(video_path)
    fps   = cap.get(cv2.CAP_PROP_FPS) or 25
    w     = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h     = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    dur   = total / fps if fps > 0 else 0
    cap.release()
    return fps, w, h, total, dur


def get_video_duration(video_path):
    _, _, _, _, dur = get_video_info(video_path)
    return dur


def model_ready():
    return (os.path.exists(INSWAPPER_PATH) and
            os.path.getsize(INSWAPPER_PATH) > 1_000_000 and
            os.path.exists(POSE_MODEL))


# ── Main processing ───────────────────────────────────────────────────────────

def process_chunk(ref_image_path, video_path, out_path, start_sec, duration_sec, progress_cb=None):
    """
    Process one video chunk:
    1. Load & segment reference character
    2. Detect reference pose
    3. For each video frame: pose-warp reference + composite + face-swap
    4. Encode to out_path with audio
    """
    # ── prepare reference ────────────────────────────────────────
    ref_bgr = cv2.imread(ref_image_path)
    if ref_bgr is None:
        raise ValueError("Cannot read reference image.")

    print("[engine] Removing background from reference image…")
    ref_bgr_nobg, ref_alpha = remove_background(ref_bgr)

    print("[engine] Detecting reference pose…")
    ref_pts = detect_pose_image(ref_bgr)

    # face embedding for insightface
    face_analyser = None
    face_swapper  = None
    ref_face      = None
    if os.path.exists(INSWAPPER_PATH):
        try:
            face_analyser = _get_face_analyser()
            face_swapper  = _get_face_swapper()
            faces = face_analyser.get(ref_bgr)
            if faces:
                ref_face = sorted(faces, key=lambda f: f.bbox[2] * f.bbox[3])[-1]
        except Exception as e:
            print(f"[engine] Face analyser warning: {e}")

    # ── trim chunk ───────────────────────────────────────────────
    trimmed = out_path + "_trim.mp4"
    subprocess.run([
        "ffmpeg", "-y",
        "-ss", str(start_sec), "-i", video_path,
        "-t", str(duration_sec), "-c", "copy", trimmed
    ], check=True, capture_output=True)

    fps, fw, fh, total_frames, _ = get_video_info(trimmed)
    if total_frames == 0:
        total_frames = max(1, int(duration_sec * fps))

    # ── video writer ─────────────────────────────────────────────
    raw_out = out_path + "_raw.avi"
    writer  = cv2.VideoWriter(raw_out,
                              cv2.VideoWriter_fourcc(*"XVID"), fps, (fw, fh))

    pose_opts = _make_pose_options(VisionRunningMode.IMAGE)

    print(f"[engine] Processing {total_frames} frames at {fw}x{fh} @ {fps:.1f}fps…")

    with PoseLandmarker.create_from_options(pose_opts) as det:
        cap = cv2.VideoCapture(trimmed)
        idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            # detect pose in video frame
            frame_pts = _run_pose(frame, det)

            out_frame = transfer_frame(
                ref_bgr_nobg, ref_alpha, ref_pts,
                frame, frame_pts,
                ref_face, face_analyser, face_swapper
            )
            writer.write(out_frame)
            idx += 1
            if progress_cb and total_frames > 0:
                progress_cb(idx / total_frames)

        cap.release()
    writer.release()

    # ── encode MP4 with audio ────────────────────────────────────
    subprocess.run([
        "ffmpeg", "-y",
        "-i", raw_out, "-i", trimmed,
        "-c:v", "libx264", "-crf", "17", "-preset", "fast",
        "-c:a", "aac",
        "-map", "0:v:0", "-map", "1:a?",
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
        "-i", list_file, "-c", "copy", final_path
    ], check=True, capture_output=True)
    os.remove(list_file)
    return final_path
