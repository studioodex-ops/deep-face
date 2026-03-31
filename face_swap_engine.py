"""
Full-body character transfer engine — v2.
Transfers the COMPLETE appearance (face, glasses, hair, skin, clothes) from a
reference image onto video frames using pose-driven TPS warping.

Key change from v1: InsightFace face-swap is NOT used as a final step,
because it strips accessories (glasses, earrings, etc.) and hides hair.
All detail comes from TPS-warped reference — glasses, hair, everything.
"""

import cv2
import numpy as np
import os
import subprocess
import threading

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

# MediaPipe 33-point landmark indices
# Face anchor points (visible in pose model)
NOSE        = 0
L_EYE_IN    = 1
R_EYE_IN    = 4
L_EAR       = 7
R_EAR       = 8
L_SHOULDER  = 11
R_SHOULDER  = 12
L_HIP       = 23
R_HIP       = 24
L_KNEE      = 25
R_KNEE      = 26
L_ANKLE     = 27
R_ANKLE     = 28

# All 33 body landmarks used for TPS control
BODY_IDX = list(range(33))


def _make_pose_options(mode):
    return PoseLandmarkerOpts(
        base_options=BaseOptions(model_asset_path=POSE_MODEL),
        running_mode=mode,
        num_poses=1,
        min_pose_detection_confidence=0.35,
        min_pose_presence_confidence=0.35,
        min_tracking_confidence=0.35,
    )


# ── Background removal ────────────────────────────────────────────────────────

def remove_background(image_bgr):
    """Return (person_bgr, alpha_mask 0-255) using rembg."""
    from rembg import remove
    from PIL import Image
    pil_img = Image.fromarray(cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB))
    out = remove(pil_img)        # RGBA PIL
    out_np = np.array(out)       # H x W x 4
    alpha = out_np[:, :, 3]
    bgr   = cv2.cvtColor(out_np[:, :, :3], cv2.COLOR_RGB2BGR)
    # Dilate mask a little to recover hair edges rembg sometimes clips
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    alpha  = cv2.dilate(alpha, kernel, iterations=2)
    alpha  = cv2.GaussianBlur(alpha, (11, 11), 0)
    return bgr, alpha


# ── Pose detection ────────────────────────────────────────────────────────────

def detect_pose_image(image_bgr):
    """Return (33, 2) pixel coords or None."""
    opts = _make_pose_options(VisionRunningMode.IMAGE)
    with PoseLandmarker.create_from_options(opts) as det:
        return _run_pose(image_bgr, det)


def _run_pose(image_bgr, detector):
    h, w = image_bgr.shape[:2]
    rgb   = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    result = detector.detect(mp_img)
    if not result.pose_landmarks:
        return None
    lm  = result.pose_landmarks[0]
    pts = np.array([(lm[i].x * w, lm[i].y * h) for i in range(len(lm))],
                   dtype=np.float32)
    return pts


# ── Synthetic head-crown landmarks ────────────────────────────────────────────

def _add_head_crown_pts(pts, img_w, img_h):
    """
    Extend the 33 MediaPipe landmarks with 5 extra synthetic points above
    the head to guide the TPS warp in the hair region.
    Returns augmented array of shape (38, 2).
    """
    nose      = pts[NOSE]
    l_ear     = pts[L_EAR]
    r_ear     = pts[R_EAR]
    l_sh      = pts[L_SHOULDER]
    r_sh      = pts[R_SHOULDER]

    mid_sh    = (l_sh + r_sh) / 2.0
    # Estimate head height as shoulder-width proxy
    shoulder_w = abs(l_sh[0] - r_sh[0])
    head_h     = max(shoulder_w * 0.85, abs(mid_sh[1] - nose[1]) * 0.7)

    up          = np.array([0.0, -1.0])       # upward direction
    crown       = nose + up * head_h           # top of forehead/hair crown
    crown_l     = np.array([l_ear[0] - shoulder_w * 0.15, nose[1] - head_h * 0.6])
    crown_r     = np.array([r_ear[0] + shoulder_w * 0.15, nose[1] - head_h * 0.6])
    far_crown_l = np.array([l_ear[0] - shoulder_w * 0.05, nose[1] - head_h * 1.1])
    far_crown_r = np.array([r_ear[0] + shoulder_w * 0.05, nose[1] - head_h * 1.1])

    extra = np.array([crown, crown_l, crown_r, far_crown_l, far_crown_r],
                     dtype=np.float32)
    # Clip to image bounds
    extra[:, 0] = extra[:, 0].clip(0, img_w - 1)
    extra[:, 1] = extra[:, 1].clip(0, img_h - 1)
    return np.vstack([pts, extra])


# ── Thin-plate spline warp ────────────────────────────────────────────────────

def tps_warp(src_image, src_pts, dst_pts, out_size, scale=0.35):
    """
    Warp src_image so that src_pts → dst_pts (inverse map via RBF).
    Computed at reduced resolution then upscaled — much faster on CPU.
    out_size = (width, height)
    """
    ow, oh = out_size
    rw     = max(1, int(ow * scale))
    rh     = max(1, int(oh * scale))

    src_s = (src_pts * scale).astype(np.float32)
    dst_s = (dst_pts * scale).astype(np.float32)

    rbf_x = si.RBFInterpolator(dst_s, src_s[:, 0],
                                kernel='thin_plate_spline', smoothing=0.5)
    rbf_y = si.RBFInterpolator(dst_s, src_s[:, 1],
                                kernel='thin_plate_spline', smoothing=0.5)

    gx, gy = np.meshgrid(np.arange(rw), np.arange(rh))
    grid   = np.stack([gx.ravel(), gy.ravel()], axis=1).astype(np.float32)

    map_x_s = rbf_x(grid).reshape(rh, rw).astype(np.float32)
    map_y_s = rbf_y(grid).reshape(rh, rw).astype(np.float32)

    # Upscale maps to full resolution
    map_x = cv2.resize(map_x_s, (ow, oh), interpolation=cv2.INTER_LINEAR) / scale
    map_y = cv2.resize(map_y_s, (ow, oh), interpolation=cv2.INTER_LINEAR) / scale

    # Resize source so its pixel coords match the map scale
    src_full = cv2.resize(src_image, (ow, oh), interpolation=cv2.INTER_LINEAR)
    warped   = cv2.remap(src_full, map_x, map_y,
                         interpolation=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return warped


# ── Per-frame transfer ────────────────────────────────────────────────────────

def transfer_frame(ref_bgr, ref_alpha, ref_pts,
                   frame_bgr, frame_pts,
                   ref_h, ref_w, frame_h, frame_w):
    """
    Composite the reference character (with ALL details: glasses, hair, clothes)
    onto frame_bgr using pose-driven TPS warping.
    No InsightFace — preserves every accessory from the reference image.
    """
    fh, fw = frame_h, frame_w

    if ref_pts is not None and frame_pts is not None:
        # Augment with synthetic head-crown points to preserve hair region
        src_aug  = _add_head_crown_pts(ref_pts,   ref_w,  ref_h)
        dst_aug  = _add_head_crown_pts(frame_pts, fw,     fh)

        ref_rgba   = np.dstack([ref_bgr, ref_alpha])
        warped_rgba = tps_warp(ref_rgba, src_aug, dst_aug, (fw, fh))
        warped_bgr  = warped_rgba[:, :, :3]
        warped_a    = warped_rgba[:, :, 3].astype(np.float32) / 255.0

    else:
        # Fallback: affine align using bounding boxes
        warped_bgr, warped_a = _affine_fallback(
            ref_bgr, ref_alpha, ref_pts, frame_pts, (fw, fh))

    # Smooth alpha edge for natural blending
    warped_a_smooth = cv2.GaussianBlur(warped_a, (15, 15), 0)

    # Composite: reference person over video background
    result  = frame_bgr.astype(np.float32)
    ref_f   = warped_bgr.astype(np.float32)
    a3      = warped_a_smooth[:, :, np.newaxis]
    result  = ref_f * a3 + result * (1.0 - a3)
    result  = np.clip(result, 0, 255).astype(np.uint8)

    return result


def _affine_fallback(ref_bgr, ref_alpha, ref_pts, frame_pts, out_wh):
    """Simple scale+translate fallback when TPS is not possible."""
    fw, fh = out_wh
    if ref_pts is not None:
        rx1, ry1 = ref_pts.min(axis=0)
        rx2, ry2 = ref_pts.max(axis=0)
    else:
        ry1, rx1 = 0, 0
        rh, rw   = ref_bgr.shape[:2]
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

    scale   = min(fw_box / rw_box, fh_box / rh_box)
    new_w   = rw_box * scale
    new_h   = rh_box * scale

    src_pts = np.float32([[rx1, ry1], [rx2, ry1], [rx1, ry2]])
    dst_pts = np.float32([
        [fx1, fy1],
        [fx1 + new_w, fy1],
        [fx1, fy1 + new_h],
    ])
    M        = cv2.getAffineTransform(src_pts, dst_pts)
    ref_rgba = np.dstack([ref_bgr, ref_alpha])
    warped   = cv2.warpAffine(ref_rgba, M, (fw, fh),
                               flags=cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_CONSTANT)
    return warped[:, :, :3], warped[:, :, 3].astype(np.float32) / 255.0


# ── Video utils ───────────────────────────────────────────────────────────────

def get_video_info(video_path):
    cap   = cv2.VideoCapture(video_path)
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
    return (os.path.exists(POSE_MODEL) and
            os.path.getsize(POSE_MODEL) > 100_000)


# ── Main processing ───────────────────────────────────────────────────────────

def process_chunk(ref_image_path, video_path, out_path,
                  start_sec, duration_sec, progress_cb=None):
    """
    Process one video chunk:
      1. Load reference image, remove background → full person (glasses, hair, clothes)
      2. Detect reference body pose
      3. For each video frame: detect pose → TPS-warp reference person → composite
      4. Encode to out_path with original audio
    """
    # ── prepare reference ────────────────────────────────────────
    ref_bgr = cv2.imread(ref_image_path)
    if ref_bgr is None:
        raise ValueError("Cannot read reference image.")
    ref_h, ref_w = ref_bgr.shape[:2]

    print("[engine] Removing background from reference image…")
    ref_bgr_nobg, ref_alpha = remove_background(ref_bgr)

    print("[engine] Detecting reference pose…")
    ref_pts = detect_pose_image(ref_bgr)
    if ref_pts is None:
        print("[engine] WARNING: No pose detected in reference image — using affine fallback.")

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
    print("[engine] Full character transfer: glasses + hair + skin + clothes ALL preserved.")

    with PoseLandmarker.create_from_options(pose_opts) as det:
        cap = cv2.VideoCapture(trimmed)
        idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            frame_pts = _run_pose(frame, det)

            out_frame = transfer_frame(
                ref_bgr_nobg, ref_alpha, ref_pts,
                frame, frame_pts,
                ref_h, ref_w, fh, fw
            )
            writer.write(out_frame)
            idx += 1
            if progress_cb and total_frames > 0:
                progress_cb(idx / total_frames)

        cap.release()
    writer.release()

    # ── encode MP4 with audio ─────────────────────────────────────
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
