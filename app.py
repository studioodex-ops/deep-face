from flask import Flask, request, jsonify, send_file, render_template_string
import os
import threading
import uuid
import time
import shutil
import traceback

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024  # 500MB

JOBS_DIR = os.path.join(os.path.dirname(__file__), "jobs")
os.makedirs(JOBS_DIR, exist_ok=True)

# Job state: {job_id: {status, progress, message, chunks, combined_path, error}}
jobs = {}
jobs_lock = threading.Lock()


def job_dir(jid):
    return os.path.join(JOBS_DIR, jid)


def update_job(jid, **kwargs):
    with jobs_lock:
        jobs[jid].update(kwargs)


HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Face Swap Video Studio — Free</title>
<style>
:root {
  --bg: #080810;
  --surface: #10101e;
  --card: #14142a;
  --border: #1c1c38;
  --accent: #7c3aed;
  --accent2: #a855f7;
  --green: #10b981;
  --red: #ef4444;
  --yellow: #f59e0b;
  --text: #e2e8f0;
  --muted: #64748b;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: var(--bg); color: var(--text); font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; min-height: 100vh; }

.header {
  background: linear-gradient(135deg, #080810 0%, #13082a 100%);
  border-bottom: 1px solid var(--border);
  padding: 1.2rem 2rem;
  display: flex; align-items: center; gap: 1rem;
}
.header-icon { font-size: 2rem; }
.header-title { font-size: 1.5rem; font-weight: 800; background: linear-gradient(90deg, #a855f7, #60a5fa); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
.header-sub { font-size: 0.8rem; color: var(--muted); margin-top: 2px; }
.free-badge { background: var(--green); color: #fff; font-size: 0.7rem; font-weight: 700; padding: 2px 8px; border-radius: 99px; margin-left: 8px; vertical-align: middle; }

.main { max-width: 1000px; margin: 0 auto; padding: 2rem 1.5rem; }

/* Cards */
.card { background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 1.4rem; margin-bottom: 1.25rem; }
.card-title { font-size: 0.72rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.1em; color: var(--accent2); margin-bottom: 1rem; display: flex; align-items: center; gap: 0.5rem; }
.step-badge { background: var(--accent); color: #fff; width: 22px; height: 22px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 0.72rem; font-weight: 700; flex-shrink: 0; }

/* Upload zones */
.upload-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
@media(max-width:640px) { .upload-grid { grid-template-columns: 1fr; } }

.dropzone {
  border: 2px dashed var(--border); border-radius: 10px; padding: 1.5rem 1rem;
  text-align: center; cursor: pointer; position: relative; min-height: 130px;
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  transition: all 0.2s;
}
.dropzone:hover, .dropzone.over { border-color: var(--accent); background: rgba(124,58,237,0.06); }
.dropzone.done { border-color: var(--green); background: rgba(16,185,129,0.05); }
.dropzone input[type=file] { position: absolute; inset: 0; opacity: 0; cursor: pointer; width: 100%; height: 100%; }
.dz-icon { font-size: 2rem; margin-bottom: 0.4rem; }
.dz-label { font-size: 0.88rem; font-weight: 500; }
.dz-hint { font-size: 0.75rem; color: var(--muted); margin-top: 0.2rem; }
.dz-name { font-size: 0.8rem; color: var(--green); font-weight: 600; margin-top: 0.4rem; word-break: break-all; }

/* Preview */
#imgPreview { width: 100%; max-height: 140px; object-fit: contain; border-radius: 8px; margin-top: 0.75rem; display: none; }
#vidPreview { width: 100%; max-height: 140px; border-radius: 8px; margin-top: 0.75rem; display: none; }

/* Settings */
.settings-row { display: flex; gap: 1rem; align-items: flex-start; flex-wrap: wrap; }
.seg-group { flex: 1; min-width: 200px; }
.seg-label { font-size: 0.8rem; color: var(--muted); margin-bottom: 0.4rem; }
.seg { display: flex; gap: 0.4rem; }
.seg-btn {
  flex: 1; padding: 0.45rem 0.5rem; border: 1px solid var(--border); border-radius: 8px;
  background: transparent; color: var(--muted); cursor: pointer; font-size: 0.82rem; font-weight: 600; transition: all 0.18s;
}
.seg-btn.active { background: var(--accent); border-color: var(--accent); color: #fff; }

/* Generate button */
.btn-gen {
  width: 100%; padding: 0.95rem; background: linear-gradient(135deg, var(--accent), var(--accent2));
  border: none; border-radius: 12px; color: #fff; font-size: 1rem; font-weight: 800; cursor: pointer;
  letter-spacing: 0.03em; transition: all 0.2s; margin-top: 0.25rem;
}
.btn-gen:hover { opacity: 0.9; box-shadow: 0 8px 24px rgba(124,58,237,0.4); }
.btn-gen:disabled { opacity: 0.45; cursor: not-allowed; box-shadow: none; }

/* Progress section */
#progressSection { display: none; }
.progress-wrap { margin-bottom: 1.25rem; }
.progress-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.4rem; }
.progress-label { font-size: 0.85rem; font-weight: 600; }
.progress-pct { font-size: 0.82rem; color: var(--accent2); font-weight: 700; }
.bar-bg { background: var(--border); border-radius: 99px; height: 8px; overflow: hidden; }
.bar-fill { height: 100%; background: linear-gradient(90deg, var(--accent), var(--accent2)); border-radius: 99px; transition: width 0.4s; width: 0%; }
.status-msg { font-size: 0.82rem; color: var(--muted); margin-top: 0.3rem; }

/* Chunks list */
.chunks-title { font-size: 0.78rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); margin-bottom: 0.6rem; }
.chunks-list { display: flex; flex-direction: column; gap: 0.5rem; }
.chunk-item {
  background: var(--surface); border: 1px solid var(--border); border-radius: 8px;
  padding: 0.6rem 1rem; display: flex; align-items: center; justify-content: space-between; gap: 1rem;
}
.chunk-info { font-size: 0.82rem; display: flex; align-items: center; gap: 0.5rem; }
.chunk-status { font-size: 0.75rem; font-weight: 700; }
.chunk-status.done { color: var(--green); }
.chunk-status.processing { color: var(--accent2); }
.chunk-status.pending { color: var(--muted); }
.chunk-status.error { color: var(--red); }
.btn-dl-chunk {
  padding: 0.35rem 0.75rem; background: var(--green); border: none; border-radius: 6px;
  color: #fff; font-size: 0.78rem; font-weight: 700; cursor: pointer; text-decoration: none; white-space: nowrap;
  transition: opacity 0.2s;
}
.btn-dl-chunk:hover { opacity: 0.85; }

/* Final video */
#finalSection { display: none; }
#finalVideo { width: 100%; border-radius: 12px; max-height: 480px; background: #000; }
.btn-dl-final {
  display: inline-flex; align-items: center; gap: 0.5rem;
  margin-top: 1rem; padding: 0.75rem 1.5rem;
  background: var(--green); border: none; border-radius: 10px;
  color: #fff; font-size: 0.92rem; font-weight: 700; text-decoration: none; cursor: pointer; transition: opacity 0.2s;
}
.btn-dl-final:hover { opacity: 0.85; }

/* Error */
#errBox { display: none; background: rgba(239,68,68,0.1); border: 1px solid rgba(239,68,68,0.3); border-radius: 10px; padding: 0.9rem 1.1rem; color: var(--red); font-size: 0.88rem; margin-bottom: 1rem; }

/* Tips */
.tips { display: flex; gap: 0.75rem; margin-bottom: 1.25rem; flex-wrap: wrap; }
.tip { flex: 1; min-width: 160px; background: rgba(124,58,237,0.07); border: 1px solid rgba(124,58,237,0.18); border-radius: 10px; padding: 0.75rem; font-size: 0.78rem; color: var(--muted); }
.tip strong { color: var(--accent2); display: block; margin-bottom: 0.2rem; font-size: 0.82rem; }

/* Spinner */
.spin { display: inline-block; width: 14px; height: 14px; border: 2px solid rgba(168,85,247,0.3); border-top-color: var(--accent2); border-radius: 50%; animation: spin 0.8s linear infinite; vertical-align: middle; margin-right: 4px; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
</head>
<body>
<div class="header">
  <div class="header-icon">🎭</div>
  <div>
    <div class="header-title">Face Swap Video Studio <span class="free-badge">100% FREE</span></div>
    <div class="header-sub">Upload reference image + motion video → Get face-swapped HD video, chunk by chunk</div>
  </div>
</div>

<div class="main">

  <div class="tips">
    <div class="tip"><strong>📸 Reference Image</strong>Clear frontal face photo — the face that will be applied to the video</div>
    <div class="tip"><strong>🎬 Motion Video</strong>Any video — the body/motion stays, only the face is replaced</div>
    <div class="tip"><strong>⏱ 10s Chunks</strong>Each chunk is processed &amp; downloadable separately — combine for long videos</div>
    <div class="tip"><strong>🆓 100% Free</strong>Runs entirely on this server — no API costs, no limits</div>
  </div>

  <div id="errBox"></div>

  <!-- Upload -->
  <div class="card">
    <div class="card-title"><div class="step-badge">1</div> Upload Files</div>
    <div class="upload-grid">
      <div>
        <div class="dropzone" id="imgZone">
          <input type="file" id="imgFile" accept="image/*">
          <div class="dz-icon">🖼️</div>
          <div class="dz-label">Reference Image</div>
          <div class="dz-hint">JPG · PNG · WEBP</div>
          <div class="dz-name" id="imgName"></div>
        </div>
        <img id="imgPreview" alt="">
      </div>
      <div>
        <div class="dropzone" id="vidZone">
          <input type="file" id="vidFile" accept="video/*">
          <div class="dz-icon">🎬</div>
          <div class="dz-label">Motion Video</div>
          <div class="dz-hint">MP4 · MOV · AVI — up to 500MB</div>
          <div class="dz-name" id="vidName"></div>
        </div>
        <video id="vidPreview" controls muted></video>
      </div>
    </div>
  </div>

  <!-- Settings -->
  <div class="card">
    <div class="card-title"><div class="step-badge">2</div> Settings</div>
    <div class="settings-row">
      <div class="seg-group">
        <div class="seg-label">Chunk duration</div>
        <div class="seg">
          <button class="seg-btn active" data-dur="10" onclick="selDur(this)">10 sec</button>
          <button class="seg-btn" data-dur="20" onclick="selDur(this)">20 sec</button>
          <button class="seg-btn" data-dur="30" onclick="selDur(this)">30 sec</button>
        </div>
      </div>
      <div class="seg-group">
        <div class="seg-label">Output quality</div>
        <div class="seg">
          <button class="seg-btn active" data-q="18" onclick="selQ(this)">High (HD)</button>
          <button class="seg-btn" data-q="14" onclick="selQ(this)">Ultra HD</button>
        </div>
      </div>
    </div>
  </div>

  <!-- Generate -->
  <div class="card">
    <div class="card-title"><div class="step-badge">3</div> Generate</div>
    <button class="btn-gen" id="genBtn" onclick="startProcessing()">✨ Start Face Swap</button>
  </div>

  <!-- Progress -->
  <div id="progressSection" class="card">
    <div class="card-title">⚙️ Processing</div>

    <div class="progress-wrap">
      <div class="progress-header">
        <span class="progress-label" id="overallLabel">Overall</span>
        <span class="progress-pct" id="overallPct">0%</span>
      </div>
      <div class="bar-bg"><div class="bar-fill" id="overallBar"></div></div>
      <div class="status-msg" id="statusMsg"><span class="spin"></span> Initialising…</div>
    </div>

    <div class="progress-wrap">
      <div class="progress-header">
        <span class="progress-label" id="chunkLabel">Current chunk</span>
        <span class="progress-pct" id="chunkPct">—</span>
      </div>
      <div class="bar-bg"><div class="bar-fill" id="chunkBar"></div></div>
    </div>

    <div class="chunks-title">Chunks</div>
    <div class="chunks-list" id="chunksList"></div>
  </div>

  <!-- Final result -->
  <div id="finalSection" class="card">
    <div class="card-title">✅ Complete — Full Video</div>
    <video id="finalVideo" controls autoplay loop></video>
    <br>
    <a class="btn-dl-final" id="dlFinal" href="#" target="_blank">⬇ Download Full Video</a>
  </div>

</div>

<script>
let chunkDur = 10;
let quality = 18;
let jobId = null;
let pollTimer = null;
let chunkData = [];

function selDur(btn) {
  document.querySelectorAll('[data-dur]').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  chunkDur = parseInt(btn.dataset.dur);
}
function selQ(btn) {
  document.querySelectorAll('[data-q]').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  quality = parseInt(btn.dataset.q);
}

// Image upload
const imgInput = document.getElementById('imgFile');
imgInput.addEventListener('change', () => {
  const f = imgInput.files[0];
  if (!f) return;
  document.getElementById('imgName').textContent = '✓ ' + f.name;
  document.getElementById('imgZone').classList.add('done');
  const p = document.getElementById('imgPreview');
  p.src = URL.createObjectURL(f); p.style.display = 'block';
});
// Video upload
const vidInput = document.getElementById('vidFile');
vidInput.addEventListener('change', () => {
  const f = vidInput.files[0];
  if (!f) return;
  document.getElementById('vidName').textContent = '✓ ' + f.name;
  document.getElementById('vidZone').classList.add('done');
  const p = document.getElementById('vidPreview');
  p.src = URL.createObjectURL(f); p.style.display = 'block';
});

// Drag over
['imgZone','vidZone'].forEach(id => {
  const el = document.getElementById(id);
  el.addEventListener('dragover', e => { e.preventDefault(); el.classList.add('over'); });
  el.addEventListener('dragleave', () => el.classList.remove('over'));
  el.addEventListener('drop', () => el.classList.remove('over'));
});

function showErr(msg) {
  const b = document.getElementById('errBox');
  b.textContent = '❌ ' + msg;
  b.style.display = 'block';
  document.getElementById('genBtn').disabled = false;
}

function setOverall(pct, msg) {
  document.getElementById('overallBar').style.width = pct + '%';
  document.getElementById('overallPct').textContent = Math.round(pct) + '%';
  if (msg !== undefined) document.getElementById('statusMsg').innerHTML = msg;
}
function setChunk(pct) {
  document.getElementById('chunkBar').style.width = pct + '%';
  document.getElementById('chunkPct').textContent = Math.round(pct) + '%';
}

function renderChunks(chunks) {
  const list = document.getElementById('chunksList');
  list.innerHTML = '';
  chunks.forEach((c, i) => {
    const item = document.createElement('div');
    item.className = 'chunk-item';
    let statusHtml = '';
    let dlHtml = '';
    if (c.status === 'done') {
      statusHtml = '<span class="chunk-status done">✓ Done</span>';
      dlHtml = `<a class="btn-dl-chunk" href="/download/chunk/${jobId}/${i}" target="_blank">⬇ Download</a>`;
    } else if (c.status === 'processing') {
      statusHtml = '<span class="chunk-status processing"><span class="spin"></span> Processing</span>';
    } else if (c.status === 'error') {
      statusHtml = '<span class="chunk-status error">✗ Error</span>';
    } else {
      statusHtml = '<span class="chunk-status pending">· Waiting</span>';
    }
    item.innerHTML = `
      <div class="chunk-info">
        <span>Chunk ${i+1}</span>
        <span style="color:var(--muted);font-size:0.75rem">${c.start}s – ${c.end}s</span>
        ${statusHtml}
      </div>
      ${dlHtml}
    `;
    list.appendChild(item);
  });
}

async function startProcessing() {
  const imgF = imgInput.files[0];
  const vidF = vidInput.files[0];
  if (!imgF || !vidF) { showErr('Please upload both a reference image and a motion video.'); return; }

  document.getElementById('errBox').style.display = 'none';
  document.getElementById('finalSection').style.display = 'none';
  document.getElementById('genBtn').disabled = true;
  document.getElementById('progressSection').style.display = 'block';
  document.getElementById('chunksList').innerHTML = '';
  setOverall(2, '<span class="spin"></span> Uploading files…');
  setChunk(0);

  const fd = new FormData();
  fd.append('reference_image', imgF);
  fd.append('motion_video', vidF);
  fd.append('chunk_duration', chunkDur);
  fd.append('quality', quality);

  try {
    const resp = await fetch('/api/start', { method: 'POST', body: fd });
    const data = await resp.json();
    if (!resp.ok || data.error) { showErr(data.error || 'Failed to start'); return; }
    jobId = data.job_id;
    chunkData = data.chunks;
    renderChunks(chunkData);
    pollTimer = setInterval(pollStatus, 2500);
  } catch(e) { showErr('Network error: ' + e.message); }
}

async function pollStatus() {
  if (!jobId) return;
  try {
    const r = await fetch('/api/job/' + jobId);
    const d = await r.json();
    if (!r.ok) return;

    const { status, progress, chunk_progress, message, chunks, combined } = d;

    setOverall(progress || 0, message ? '<span class="spin"></span> ' + message : undefined);
    if (chunk_progress !== undefined) setChunk(chunk_progress * 100);
    if (chunks) { chunkData = chunks; renderChunks(chunks); }

    if (status === 'done') {
      clearInterval(pollTimer);
      setOverall(100, '✅ Complete!');
      document.getElementById('overallPct').textContent = '100%';
      document.getElementById('chunkBar').style.width = '100%';
      document.getElementById('chunkPct').textContent = '100%';
      document.getElementById('genBtn').disabled = false;
      if (combined) {
        document.getElementById('finalSection').style.display = 'block';
        document.getElementById('finalVideo').src = '/download/final/' + jobId;
        document.getElementById('dlFinal').href = '/download/final/' + jobId;
      }
    } else if (status === 'error') {
      clearInterval(pollTimer);
      showErr(d.error || 'Processing error');
    }
  } catch(e) { /* ignore poll errors */ }
}
</script>
</body>
</html>
"""


def run_job(jid, ref_path, vid_path, chunk_dur, quality):
    try:
        import face_swap_engine as fse

        duration = fse.get_video_duration(vid_path)
        if duration <= 0:
            raise ValueError("Could not read video duration. Please use a valid MP4/MOV file.")

        # build chunk list
        chunks = []
        t = 0
        while t < duration:
            end = min(t + chunk_dur, duration)
            chunks.append({"start": round(t, 1), "end": round(end, 1), "status": "pending", "path": None})
            t += chunk_dur

        update_job(jid, chunks=chunks, status="running", message="Starting…")

        completed_paths = []

        for i, chunk in enumerate(chunks):
            out_name = os.path.join(job_dir(jid), f"chunk_{i:03d}.mp4")
            update_job(jid,
                       message=f"Processing chunk {i+1} of {len(chunks)} ({chunk['start']}s–{chunk['end']}s)…",
                       progress=int((i / len(chunks)) * 90),
                       chunk_progress=0)

            chunks[i]["status"] = "processing"
            update_job(jid, chunks=list(chunks))

            def progress_cb(p, idx=i, total=len(chunks)):
                update_job(jid,
                           chunk_progress=p,
                           progress=int(((idx + p) / total) * 90))

            import face_swap_engine as fse2
            try:
                fse2.process_chunk(ref_path, vid_path, out_name, chunk["start"], chunk_dur, progress_cb)
            except subprocess.CalledProcessError as e:
                raise RuntimeError(f"ffmpeg error in chunk {i+1}: {e.stderr.decode()[:300]}")

            # re-encode with quality
            import subprocess
            final_name = os.path.join(job_dir(jid), f"chunk_{i:03d}_final.mp4")
            subprocess.run([
                "ffmpeg", "-y", "-i", out_name,
                "-c:v", "libx264", "-crf", str(quality),
                "-preset", "fast", "-c:a", "copy",
                final_name
            ], check=True, capture_output=True)
            if os.path.exists(out_name):
                os.remove(out_name)

            chunks[i]["status"] = "done"
            chunks[i]["path"] = final_name
            completed_paths.append(final_name)
            update_job(jid, chunks=list(chunks), progress=int(((i + 1) / len(chunks)) * 90))

        # combine
        update_job(jid, message="Combining all chunks into final video…", progress=92)
        combined_path = os.path.join(job_dir(jid), "final.mp4")
        import face_swap_engine as fse3
        if len(completed_paths) == 1:
            import shutil as sh
            sh.copy(completed_paths[0], combined_path)
        else:
            fse3.combine_videos(completed_paths, combined_path)

        update_job(jid, status="done", progress=100, message="Done!", combined=combined_path, chunk_progress=1.0)

    except Exception as e:
        update_job(jid, status="error", error=str(e) + "\n" + traceback.format_exc())


import subprocess


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/api/start", methods=["POST"])
def api_start():
    ref_img = request.files.get("reference_image")
    mot_vid = request.files.get("motion_video")
    chunk_dur = int(request.form.get("chunk_duration", 10))
    quality = int(request.form.get("quality", 18))

    if not ref_img or not mot_vid:
        return jsonify({"error": "Both reference image and motion video are required."}), 400

    jid = str(uuid.uuid4())[:8]
    d = job_dir(jid)
    os.makedirs(d, exist_ok=True)

    ref_ext = os.path.splitext(ref_img.filename)[1] or ".jpg"
    vid_ext = os.path.splitext(mot_vid.filename)[1] or ".mp4"
    ref_path = os.path.join(d, "reference" + ref_ext)
    vid_path = os.path.join(d, "motion" + vid_ext)
    ref_img.save(ref_path)
    mot_vid.save(vid_path)

    # quick check on video
    try:
        import face_swap_engine as fse
        dur = fse.get_video_duration(vid_path)
        if dur <= 0:
            return jsonify({"error": "Cannot read video. Please upload a valid MP4/MOV file."}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    # build chunk info
    chunks = []
    t = 0.0
    while t < dur:
        end = min(t + chunk_dur, dur)
        chunks.append({"start": round(t, 1), "end": round(end, 1), "status": "pending", "path": None})
        t += chunk_dur

    with jobs_lock:
        jobs[jid] = {
            "status": "running",
            "progress": 0,
            "chunk_progress": 0,
            "message": "Uploading…",
            "chunks": chunks,
            "combined": None,
            "error": None
        }

    t = threading.Thread(target=run_job, args=(jid, ref_path, vid_path, chunk_dur, quality), daemon=True)
    t.start()

    return jsonify({"job_id": jid, "chunks": chunks})


@app.route("/api/job/<jid>")
def api_job(jid):
    with jobs_lock:
        job = jobs.get(jid)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    result = {
        "status": job["status"],
        "progress": job["progress"],
        "chunk_progress": job.get("chunk_progress", 0),
        "message": job["message"],
        "chunks": [{"start": c["start"], "end": c["end"], "status": c["status"]} for c in job["chunks"]],
        "error": job.get("error"),
        "combined": bool(job.get("combined"))
    }
    return jsonify(result)


@app.route("/download/chunk/<jid>/<int:idx>")
def dl_chunk(jid, idx):
    with jobs_lock:
        job = jobs.get(jid)
    if not job:
        return "Job not found", 404
    chunks = job["chunks"]
    if idx >= len(chunks) or chunks[idx]["status"] != "done":
        return "Chunk not ready", 404
    path = chunks[idx]["path"]
    if not path or not os.path.exists(path):
        return "File not found", 404
    return send_file(path, mimetype="video/mp4",
                     download_name=f"chunk_{idx+1}.mp4", as_attachment=True)


@app.route("/download/final/<jid>")
def dl_final(jid):
    with jobs_lock:
        job = jobs.get(jid)
    if not job or not job.get("combined"):
        return "Not ready", 404
    path = job["combined"]
    if not os.path.exists(path):
        return "File not found", 404
    return send_file(path, mimetype="video/mp4",
                     download_name="face_swap_final.mp4", as_attachment=True)


@app.route("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
