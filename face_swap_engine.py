import cv2
import numpy as np
import mediapipe as mp
import os
import subprocess
import tempfile
import shutil

mp_face_mesh = mp.solutions.face_mesh

FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288,
             397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136,
             172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]

TRIANGULATION_INDICES = [
    [127, 34, 139], [11, 0, 37], [232, 231, 120], [72, 37, 39],
    [128, 121, 47], [232, 121, 128], [104, 69, 67], [175, 171, 148],
    [157, 154, 155], [118, 50, 101], [73, 39, 40], [9, 151, 108],
    [48, 115, 131], [194, 204, 211], [74, 40, 185], [80, 42, 81],
    [35, 31, 228], [35, 228, 229], [140, 173, 172], [176, 140, 149],
    [150, 176, 149], [171, 170, 148], [176, 148, 140], [139, 34, 156],
    [163, 54, 161], [100, 101, 50], [120, 203, 108], [113, 225, 224],
    [189, 190, 173], [172, 171, 170], [100, 47, 101], [184, 74, 185],
    [196, 174, 197], [143, 111, 117], [145, 146, 91], [164, 163, 161],
    [17, 84, 18], [43, 204, 206], [156, 34, 143], [143, 34, 111],
    [108, 120, 9], [35, 229, 30], [170, 169, 168], [58, 172, 140],
    [115, 48, 219], [42, 80, 194], [80, 81, 194], [85, 84, 17],
    [206, 43, 165], [79, 215, 166], [78, 79, 166], [138, 135, 172],
    [139, 156, 138], [172, 135, 136], [136, 135, 169], [135, 170, 169],
    [168, 169, 196], [174, 168, 197], [136, 169, 170], [196, 197, 198],
    [198, 199, 200], [200, 201, 202], [196, 200, 199], [195, 196, 3],
    [3, 196, 199], [198, 197, 284], [5, 4, 48], [51, 45, 4],
]

def get_landmarks(image, face_mesh):
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    results = face_mesh.process(rgb)
    if not results.multi_face_landmarks:
        return None
    h, w = image.shape[:2]
    lm = results.multi_face_landmarks[0].landmark
    points = np.array([(int(p.x * w), int(p.y * h)) for p in lm], dtype=np.int32)
    return points


def color_correct(src_face, dst_face, mask):
    src_mean = cv2.mean(src_face, mask=mask)[:3]
    dst_mean = cv2.mean(dst_face, mask=mask)[:3]
    result = src_face.astype(np.float32)
    for c in range(3):
        if src_mean[c] > 1:
            result[:, :, c] *= (dst_mean[c] / src_mean[c])
    return np.clip(result, 0, 255).astype(np.uint8)


def get_face_mask(image, points):
    mask = np.zeros(image.shape[:2], dtype=np.uint8)
    hull = cv2.convexHull(points[FACE_OVAL])
    cv2.fillConvexPoly(mask, hull, 255)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    mask = cv2.erode(mask, kernel, iterations=2)
    return mask


def swap_faces(src_img, dst_img, src_pts, dst_pts):
    h, w = dst_img.shape[:2]

    hull_dst = cv2.convexHull(dst_pts[FACE_OVAL], returnPoints=False)
    hull_src_idx = [hull_dst[i][0] for i in range(len(hull_dst))]
    hull_src = np.array([src_pts[FACE_OVAL[i % len(FACE_OVAL)]] for i in range(len(hull_dst))], dtype=np.int32)
    hull_dst_pts = np.array([dst_pts[FACE_OVAL[hull_dst[i][0] % len(FACE_OVAL)]] for i in range(len(hull_dst))], dtype=np.int32)

    # warp entire src face onto dst canvas
    src_hull_float = np.float32(hull_src).reshape(-1, 1, 2)
    dst_hull_float = np.float32(hull_dst_pts).reshape(-1, 1, 2)

    M, _ = cv2.findHomography(src_hull_float, dst_hull_float, cv2.RANSAC)
    if M is None:
        mat = cv2.estimateAffinePartial2D(src_hull_float, dst_hull_float)[0]
        warped = cv2.warpAffine(src_img, mat, (w, h), flags=cv2.INTER_LINEAR)
    else:
        warped = cv2.warpPerspective(src_img, M, (w, h), flags=cv2.INTER_LINEAR)

    # color correct
    mask = get_face_mask(dst_img, dst_pts)
    warped = color_correct(warped, dst_img, mask)

    # seamless clone
    mask_bgr = cv2.merge([mask, mask, mask])
    center_pts = dst_pts[FACE_OVAL]
    cx = int(center_pts[:, 0].mean())
    cy = int(center_pts[:, 1].mean())
    cx = np.clip(cx, 1, w - 2)
    cy = np.clip(cy, 1, h - 2)

    try:
        result = cv2.seamlessClone(warped, dst_img, mask, (cx, cy), cv2.NORMAL_CLONE)
    except Exception:
        result = dst_img.copy()
        result[mask > 0] = warped[mask > 0]

    return result


def process_chunk(src_image_path, video_path, out_path, start_sec, duration_sec, progress_cb=None):
    src_img = cv2.imread(src_image_path)
    if src_img is None:
        raise ValueError("Cannot read reference image")

    with mp_face_mesh.FaceMesh(
        static_image_mode=True,
        max_num_faces=1,
        refine_landmarks=True,
        min_detection_confidence=0.5
    ) as fm:
        src_pts = get_landmarks(src_img, fm)

    if src_pts is None:
        raise ValueError("No face detected in reference image. Please use a clear frontal face photo.")

    # trim chunk with ffmpeg
    trimmed = out_path + "_trimmed.mp4"
    subprocess.run([
        "ffmpeg", "-y",
        "-ss", str(start_sec),
        "-i", video_path,
        "-t", str(duration_sec),
        "-c", "copy",
        trimmed
    ], check=True, capture_output=True)

    cap = cv2.VideoCapture(trimmed)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    fw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    fh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    raw_out = out_path + "_raw.avi"
    writer = cv2.VideoWriter(raw_out, cv2.VideoWriter_fourcc(*'XVID'), fps, (fw, fh))

    with mp_face_mesh.FaceMesh(
        static_image_mode=False,
        max_num_faces=1,
        refine_landmarks=True,
        min_detection_confidence=0.5,
        min_tracking_confidence=0.5
    ) as fm_vid:
        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            dst_pts = get_landmarks(frame, fm_vid)
            if dst_pts is not None:
                try:
                    frame = swap_faces(src_img, frame, src_pts, dst_pts)
                except Exception:
                    pass  # keep original frame on error
            writer.write(frame)
            frame_idx += 1
            if progress_cb and total_frames > 0:
                progress_cb(frame_idx / total_frames)

    cap.release()
    writer.release()

    # encode to mp4 with audio
    subprocess.run([
        "ffmpeg", "-y",
        "-i", raw_out,
        "-i", trimmed,
        "-c:v", "libx264",
        "-crf", "18",
        "-preset", "fast",
        "-c:a", "aac",
        "-map", "0:v:0",
        "-map", "1:a?",
        out_path
    ], check=True, capture_output=True)

    os.remove(raw_out)
    os.remove(trimmed)
    return out_path


def combine_videos(video_paths, final_path):
    list_file = final_path + "_list.txt"
    with open(list_file, "w") as f:
        for p in video_paths:
            abs_p = os.path.abspath(p)
            f.write(f"file '{abs_p}'\n")
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", list_file,
        "-c", "copy",
        final_path
    ], check=True, capture_output=True)
    os.remove(list_file)
    return final_path


def get_video_duration(video_path):
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    return frames / fps if fps > 0 else 0
