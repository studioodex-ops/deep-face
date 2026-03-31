"""
Motion video engine — CPU-based, free.
Takes: image + alpha mask + motion vectors + camera params
Produces: animated MP4 where the masked subject moves along the trajectory.
"""

import cv2
import numpy as np
import os
import subprocess
import base64
import io
from PIL import Image


def b64_to_cv2(b64_str):
    b64_str = b64_str.split(",")[-1]
    data = base64.b64decode(b64_str)
    arr = np.frombuffer(data, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)


def cv2_to_b64(img):
    _, buf = cv2.imencode(".png", img)
    return base64.b64encode(buf).decode()


def _inpaint_background(frame, mask_u8):
    """Fill in the area where the subject was, using surrounding pixels."""
    dilated = cv2.dilate(mask_u8, np.ones((5, 5), np.uint8), iterations=3)
    return cv2.inpaint(frame, dilated, 7, cv2.INPAINT_TELEA)


def _apply_camera(frame, pan, tilt, zoom, roll):
    """
    Apply camera transform to a frame.
    pan/tilt: pixels to shift (positive = right/down)
    zoom: scale factor (1.0 = no zoom, 1.2 = zoom in)
    roll: degrees to rotate
    """
    h, w = frame.shape[:2]
    cx, cy = w / 2, h / 2

    # Build combined affine: scale + rotate + translate
    angle = roll
    scale = zoom
    M = cv2.getRotationMatrix2D((cx, cy), angle, scale)
    M[0, 2] += pan
    M[1, 2] += tilt
    return cv2.warpAffine(frame, M, (w, h), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REFLECT)


def _smooth_trajectory(n_frames, vectors, speed):
    """
    Build per-frame (dx, dy) offsets for all motion vectors combined.
    vectors: list of {x1,y1,x2,y2,speed_mul}
    Returns list of lists: offsets[obj_idx][frame_idx] = (dx, dy)
    """
    results = []
    for v in vectors:
        dx_total = (v["x2"] - v["x1"]) * speed * v.get("speed_mul", 1.0)
        dy_total = (v["y2"] - v["y1"]) * speed * v.get("speed_mul", 1.0)
        # Use ease-in-out curve
        t_vals = np.linspace(0, 1, n_frames)
        ease = t_vals * t_vals * (3 - 2 * t_vals)  # smoothstep
        offsets = [(dx_total * e, dy_total * e) for e in ease]
        results.append(offsets)
    return results


def generate_video(base_image_b64, mask_b64, vectors, camera,
                   duration=5, fps=24, crf=18, progress_cb=None):
    """
    Generate animated video from static image + mask + motion vectors.

    Parameters
    ----------
    base_image_b64 : str  base64 PNG/JPG of the scene
    mask_b64 : str        base64 PNG of alpha mask (white = subject)
    vectors : list[dict]  [{x1,y1,x2,y2,speed_mul,color,label}]
    camera : dict         {pan, tilt, zoom, roll}
    duration : int        seconds
    fps : int
    crf : int             H.264 quality (lower = better)
    progress_cb : callable(float 0-1)

    Returns
    -------
    bytes  MP4 video bytes
    """
    n_frames = int(duration * fps)

    # ── load inputs ──────────────────────────────────────────────────────────
    base = b64_to_cv2(base_image_b64)
    if base is None:
        raise ValueError("Cannot decode base image")
    if base.shape[2] == 4:
        base = cv2.cvtColor(base, cv2.COLOR_BGRA2BGR)

    mask_img = b64_to_cv2(mask_b64)
    if mask_img is None:
        mask_u8 = np.zeros(base.shape[:2], dtype=np.uint8)
    else:
        if len(mask_img.shape) == 3:
            mask_u8 = cv2.cvtColor(mask_img, cv2.COLOR_BGR2GRAY)
        else:
            mask_u8 = mask_img
        mask_u8 = cv2.resize(mask_u8, (base.shape[1], base.shape[0]))
        _, mask_u8 = cv2.threshold(mask_u8, 64, 255, cv2.THRESH_BINARY)

    h, w = base.shape[:2]
    speed = float(camera.get("speed", 1.0))
    pan_total   = float(camera.get("pan",  0.0)) * w * 0.1
    tilt_total  = float(camera.get("tilt", 0.0)) * h * 0.1
    zoom_total  = float(camera.get("zoom", 0.0))   # additive delta
    roll_total  = float(camera.get("roll", 0.0)) * 5.0

    # build inpainted background (what's behind the subject)
    bg = _inpaint_background(base.copy(), mask_u8)

    # subject image (BGRA with alpha from mask)
    subject_bgr = base.copy()
    subject_bgr[mask_u8 == 0] = 0

    # per-frame trajectory offsets
    traj_offsets = _smooth_trajectory(n_frames, vectors if vectors else [], speed)

    # ── encode to MP4 ────────────────────────────────────────────────────────
    import tempfile
    tmp_dir = tempfile.mkdtemp()
    raw_path = os.path.join(tmp_dir, "raw.avi")
    out_path = os.path.join(tmp_dir, "out.mp4")

    fourcc = cv2.VideoWriter_fourcc(*"XVID")
    writer = cv2.VideoWriter(raw_path, fourcc, fps, (w, h))

    for fi in range(n_frames):
        frame = bg.copy()
        t = fi / max(n_frames - 1, 1)
        ease = t * t * (3 - 2 * t)

        # composite each masked object at its new position
        for obj_idx, offsets in enumerate(traj_offsets):
            dx, dy = offsets[fi]
            dx, dy = int(round(dx)), int(round(dy))

            # shift subject
            M_shift = np.float32([[1, 0, dx], [0, 1, dy]])
            shifted_subj = cv2.warpAffine(
                subject_bgr, M_shift, (w, h),
                flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
            shifted_mask = cv2.warpAffine(
                mask_u8, M_shift, (w, h),
                flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT)

            # paste over frame
            alpha3 = shifted_mask.astype(np.float32)[:, :, np.newaxis] / 255.0
            frame = (shifted_subj.astype(np.float32) * alpha3 +
                     frame.astype(np.float32) * (1.0 - alpha3))
            frame = np.clip(frame, 0, 255).astype(np.uint8)

        # camera motion
        cam_pan  = pan_total * ease
        cam_tilt = tilt_total * ease
        cam_zoom = 1.0 + zoom_total * ease
        cam_roll = roll_total * ease
        frame = _apply_camera(frame, cam_pan, cam_tilt, cam_zoom, cam_roll)

        writer.write(frame)
        if progress_cb:
            progress_cb((fi + 1) / n_frames)

    writer.release()

    # H.264 encode
    subprocess.run([
        "ffmpeg", "-y", "-i", raw_path,
        "-c:v", "libx264", "-crf", str(crf),
        "-preset", "fast", "-pix_fmt", "yuv420p",
        out_path
    ], check=True, capture_output=True)

    with open(out_path, "rb") as f:
        video_bytes = f.read()

    import shutil
    shutil.rmtree(tmp_dir, ignore_errors=True)
    return video_bytes
