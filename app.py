from flask import Flask, request, jsonify, render_template_string
import os
import jwt
import time
import requests
import base64

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 200 * 1024 * 1024  # 200MB

KLING_BASE_URL = "https://api.klingai.com"


def generate_token():
    access_key = os.environ.get("KLING_ACCESS_KEY", "")
    secret_key = os.environ.get("KLING_SECRET_KEY", "")
    if not access_key or not secret_key:
        return None
    now = int(time.time())
    payload = {
        "iss": access_key,
        "exp": now + 1800,
        "nbf": now - 5
    }
    return jwt.encode(payload, secret_key, algorithm="HS256")


def kling_headers():
    token = generate_token()
    if not token:
        return None
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }


HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Motion Capture Studio</title>
<style>
  :root {
    --bg: #0a0a0f;
    --surface: #12121c;
    --border: #1e1e30;
    --accent: #7c3aed;
    --accent2: #a855f7;
    --text: #e2e8f0;
    --muted: #64748b;
    --success: #10b981;
    --error: #ef4444;
    --warning: #f59e0b;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    min-height: 100vh;
  }

  /* Header */
  .header {
    background: linear-gradient(135deg, #0a0a0f 0%, #12082a 100%);
    border-bottom: 1px solid var(--border);
    padding: 1.5rem 2rem;
    display: flex;
    align-items: center;
    gap: 1rem;
  }
  .header-logo { font-size: 2rem; }
  .header-title { font-size: 1.6rem; font-weight: 700; background: linear-gradient(90deg, #a855f7, #60a5fa); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .header-sub { font-size: 0.85rem; color: var(--muted); margin-top: 2px; }

  /* Status banner */
  .status-banner {
    padding: 0.75rem 2rem;
    font-size: 0.85rem;
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }
  .status-banner.ok { background: rgba(16, 185, 129, 0.1); border-bottom: 1px solid rgba(16, 185, 129, 0.2); color: var(--success); }
  .status-banner.warn { background: rgba(245, 158, 11, 0.1); border-bottom: 1px solid rgba(245, 158, 11, 0.2); color: var(--warning); }

  /* Main layout */
  .main { max-width: 1100px; margin: 0 auto; padding: 2rem; }

  /* Step layout */
  .steps-row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 1.5rem;
    margin-bottom: 1.5rem;
  }
  @media (max-width: 700px) { .steps-row { grid-template-columns: 1fr; } }

  /* Card */
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 1.5rem;
  }
  .card-title {
    font-size: 0.75rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    color: var(--accent2);
    margin-bottom: 0.75rem;
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }
  .step-num {
    background: var(--accent);
    color: #fff;
    width: 22px; height: 22px;
    border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 0.75rem; font-weight: 700;
    flex-shrink: 0;
  }

  /* Drop zone */
  .drop-zone {
    border: 2px dashed var(--border);
    border-radius: 12px;
    padding: 2rem 1rem;
    text-align: center;
    cursor: pointer;
    transition: all 0.2s;
    position: relative;
    min-height: 140px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
  }
  .drop-zone:hover, .drop-zone.drag-over {
    border-color: var(--accent);
    background: rgba(124, 58, 237, 0.05);
  }
  .drop-zone.has-file { border-color: var(--success); background: rgba(16, 185, 129, 0.05); }
  .drop-zone input[type=file] {
    position: absolute; inset: 0;
    opacity: 0; cursor: pointer; width: 100%; height: 100%;
  }
  .drop-icon { font-size: 2.5rem; margin-bottom: 0.5rem; }
  .drop-label { font-size: 0.9rem; color: var(--text); font-weight: 500; }
  .drop-hint { font-size: 0.78rem; color: var(--muted); margin-top: 0.25rem; }
  .drop-file-name { font-size: 0.85rem; color: var(--success); font-weight: 600; margin-top: 0.5rem; word-break: break-all; }

  /* Preview thumbnail */
  .preview-thumb {
    width: 100%; max-height: 160px;
    object-fit: contain;
    border-radius: 8px;
    margin-top: 0.75rem;
    display: none;
  }
  .preview-video {
    width: 100%; max-height: 160px;
    border-radius: 8px;
    margin-top: 0.75rem;
    display: none;
  }

  /* Form elements */
  label { font-size: 0.85rem; color: var(--muted); display: block; margin-bottom: 0.4rem; }
  input[type=text], textarea, select {
    width: 100%;
    background: #0d0d18;
    border: 1px solid var(--border);
    color: var(--text);
    border-radius: 8px;
    padding: 0.6rem 0.85rem;
    font-size: 0.9rem;
    outline: none;
    font-family: inherit;
    transition: border-color 0.2s;
  }
  input[type=text]:focus, textarea:focus, select:focus { border-color: var(--accent); }
  textarea { resize: vertical; min-height: 80px; }
  .form-row { margin-bottom: 1rem; }

  /* Segmented control */
  .seg-control { display: flex; gap: 0.5rem; margin-bottom: 1rem; }
  .seg-btn {
    flex: 1;
    padding: 0.5rem;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: transparent;
    color: var(--muted);
    cursor: pointer;
    font-size: 0.82rem;
    font-weight: 600;
    transition: all 0.2s;
  }
  .seg-btn.active {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
  }

  /* Generate button */
  .btn-generate {
    width: 100%;
    padding: 1rem;
    background: linear-gradient(135deg, var(--accent), var(--accent2));
    border: none;
    border-radius: 12px;
    color: #fff;
    font-size: 1rem;
    font-weight: 700;
    cursor: pointer;
    transition: all 0.2s;
    margin-top: 0.5rem;
    letter-spacing: 0.03em;
  }
  .btn-generate:hover { opacity: 0.9; transform: translateY(-1px); box-shadow: 0 8px 24px rgba(124,58,237,0.4); }
  .btn-generate:disabled { opacity: 0.5; cursor: not-allowed; transform: none; box-shadow: none; }

  /* Progress */
  .progress-card {
    display: none;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 2rem;
    text-align: center;
    margin-bottom: 1.5rem;
  }
  .progress-card.visible { display: block; }
  .spinner {
    width: 56px; height: 56px;
    border: 4px solid var(--border);
    border-top-color: var(--accent2);
    border-radius: 50%;
    animation: spin 0.9s linear infinite;
    margin: 0 auto 1rem;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  .progress-title { font-size: 1.1rem; font-weight: 700; margin-bottom: 0.5rem; }
  .progress-sub { color: var(--muted); font-size: 0.85rem; }
  .progress-bar-wrap { background: var(--border); border-radius: 99px; height: 6px; margin: 1rem 0; overflow: hidden; }
  .progress-bar { height: 100%; background: linear-gradient(90deg, var(--accent), var(--accent2)); border-radius: 99px; transition: width 0.5s; width: 0%; }
  .progress-eta { color: var(--muted); font-size: 0.8rem; }

  /* Result */
  .result-card {
    display: none;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 2rem;
    margin-bottom: 1.5rem;
  }
  .result-card.visible { display: block; }
  .result-title { font-size: 1rem; font-weight: 700; color: var(--success); margin-bottom: 1rem; display: flex; align-items: center; gap: 0.5rem; }
  .result-video { width: 100%; border-radius: 12px; background: #000; max-height: 500px; }
  .btn-download {
    display: inline-flex; align-items: center; gap: 0.5rem;
    margin-top: 1rem;
    padding: 0.75rem 1.5rem;
    background: var(--success);
    border: none; border-radius: 10px;
    color: #fff; font-weight: 700; font-size: 0.9rem;
    text-decoration: none;
    cursor: pointer;
    transition: opacity 0.2s;
  }
  .btn-download:hover { opacity: 0.85; }

  /* Error */
  .error-box {
    display: none;
    background: rgba(239, 68, 68, 0.1);
    border: 1px solid rgba(239,68,68,0.3);
    border-radius: 12px;
    padding: 1rem 1.25rem;
    color: var(--error);
    font-size: 0.9rem;
    margin-bottom: 1.5rem;
  }
  .error-box.visible { display: block; }

  /* Tips */
  .tips { display: flex; gap: 1rem; margin-bottom: 1.5rem; flex-wrap: wrap; }
  .tip {
    flex: 1; min-width: 180px;
    background: rgba(124,58,237,0.08);
    border: 1px solid rgba(124,58,237,0.2);
    border-radius: 10px;
    padding: 0.85rem 1rem;
    font-size: 0.8rem;
    color: var(--muted);
  }
  .tip strong { color: var(--accent2); display: block; margin-bottom: 0.2rem; }
</style>
</head>
<body>

<div class="header">
  <div class="header-logo">🎭</div>
  <div>
    <div class="header-title">Motion Capture Studio</div>
    <div class="header-sub">Upload a reference image · Upload a motion video · Get your AI-generated result</div>
  </div>
</div>

{% if not has_keys %}
<div class="status-banner warn">
  ⚠️ Kling API keys are not configured. Please add KLING_ACCESS_KEY and KLING_SECRET_KEY in Secrets to enable generation.
</div>
{% else %}
<div class="status-banner ok">
  ✓ Kling API connected and ready
</div>
{% endif %}

<div class="main">

  <!-- Tips -->
  <div class="tips">
    <div class="tip"><strong>📸 Reference Image</strong>Clear, full-body or face photo of the person whose appearance you want to use</div>
    <div class="tip"><strong>🎬 Motion Video</strong>A video whose movements / motion will be applied to the reference person</div>
    <div class="tip"><strong>✨ HD Quality</strong>Kling generates high-quality video preserving face & body details from your image</div>
    <div class="tip"><strong>⏱ Processing Time</strong>Usually 2–5 minutes. The result will appear automatically</div>
  </div>

  <!-- Error -->
  <div class="error-box" id="errorBox"></div>

  <!-- Progress -->
  <div class="progress-card" id="progressCard">
    <div class="spinner"></div>
    <div class="progress-title">Generating your video…</div>
    <div class="progress-sub" id="progressSub">Submitting task to Kling AI</div>
    <div class="progress-bar-wrap"><div class="progress-bar" id="progressBar"></div></div>
    <div class="progress-eta" id="progressEta">This may take 2–5 minutes</div>
  </div>

  <!-- Result -->
  <div class="result-card" id="resultCard">
    <div class="result-title">✅ Generation Complete!</div>
    <video class="result-video" id="resultVideo" controls autoplay loop></video>
    <br>
    <a class="btn-download" id="downloadBtn" target="_blank">⬇ Download Video</a>
  </div>

  <form id="mainForm">
    <div class="steps-row">
      <!-- Step 1: Reference Image -->
      <div class="card">
        <div class="card-title"><div class="step-num">1</div> Reference Image</div>
        <div class="drop-zone" id="imageZone">
          <input type="file" id="referenceImage" name="reference_image" accept="image/*" required>
          <div class="drop-icon">🖼️</div>
          <div class="drop-label">Drop your reference image here</div>
          <div class="drop-hint">JPG, PNG, WEBP — max 10MB</div>
          <div class="drop-file-name" id="imageFileName"></div>
        </div>
        <img class="preview-thumb" id="imagePreview" alt="Preview">
      </div>

      <!-- Step 2: Motion Video -->
      <div class="card">
        <div class="card-title"><div class="step-num">2</div> Motion Video</div>
        <div class="drop-zone" id="videoZone">
          <input type="file" id="motionVideo" name="motion_video" accept="video/*" required>
          <div class="drop-icon">🎬</div>
          <div class="drop-label">Drop your motion video here</div>
          <div class="drop-hint">MP4, MOV, AVI — max 100MB</div>
          <div class="drop-file-name" id="videoFileName"></div>
        </div>
        <video class="preview-video" id="videoPreview" controls muted></video>
      </div>
    </div>

    <!-- Step 3: Settings -->
    <div class="card" style="margin-bottom:1.5rem;">
      <div class="card-title"><div class="step-num">3</div> Generation Settings</div>

      <div class="form-row">
        <label>Model Quality</label>
        <div class="seg-control">
          <button type="button" class="seg-btn active" data-model="kling-v1-6" onclick="selectModel(this)">Kling v1.6 — Balanced</button>
          <button type="button" class="seg-btn" data-model="kling-v2-master" onclick="selectModel(this)">Kling v2 Master — Best</button>
        </div>
      </div>

      <div class="form-row">
        <label>Duration</label>
        <div class="seg-control">
          <button type="button" class="seg-btn active" data-dur="5" onclick="selectDur(this)">5 seconds</button>
          <button type="button" class="seg-btn" data-dur="10" onclick="selectDur(this)">10 seconds</button>
        </div>
      </div>

      <div class="form-row">
        <label>Motion prompt (optional) — describe the action, e.g. "dancing gracefully", "walking confidently"</label>
        <textarea id="motionPrompt" placeholder="e.g. person dancing with arms raised, smooth natural movement..."></textarea>
      </div>

      <button type="submit" class="btn-generate" id="generateBtn">✨ Generate Motion Capture Video</button>
    </div>
  </form>

</div>

<script>
  let selectedModel = "kling-v1-6";
  let selectedDur = "5";
  let taskId = null;
  let pollInterval = null;
  let pollStart = null;

  function selectModel(btn) {
    document.querySelectorAll('[data-model]').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    selectedModel = btn.dataset.model;
  }
  function selectDur(btn) {
    document.querySelectorAll('[data-dur]').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    selectedDur = btn.dataset.dur;
  }

  // Image drop zone
  const imageInput = document.getElementById('referenceImage');
  const imageZone = document.getElementById('imageZone');
  imageInput.addEventListener('change', function() {
    if (this.files[0]) {
      const name = this.files[0].name;
      document.getElementById('imageFileName').textContent = '✓ ' + name;
      imageZone.classList.add('has-file');
      const preview = document.getElementById('imagePreview');
      preview.src = URL.createObjectURL(this.files[0]);
      preview.style.display = 'block';
    }
  });
  ['dragover','dragenter'].forEach(e => imageZone.addEventListener(e, ev => { ev.preventDefault(); imageZone.classList.add('drag-over'); }));
  ['dragleave','drop'].forEach(e => imageZone.addEventListener(e, () => imageZone.classList.remove('drag-over')));

  // Video drop zone
  const videoInput = document.getElementById('motionVideo');
  const videoZone = document.getElementById('videoZone');
  videoInput.addEventListener('change', function() {
    if (this.files[0]) {
      const name = this.files[0].name;
      document.getElementById('videoFileName').textContent = '✓ ' + name;
      videoZone.classList.add('has-file');
      const preview = document.getElementById('videoPreview');
      preview.src = URL.createObjectURL(this.files[0]);
      preview.style.display = 'block';
    }
  });
  ['dragover','dragenter'].forEach(e => videoZone.addEventListener(e, ev => { ev.preventDefault(); videoZone.classList.add('drag-over'); }));
  ['dragleave','drop'].forEach(e => videoZone.addEventListener(e, () => videoZone.classList.remove('drag-over')));

  function showError(msg) {
    const box = document.getElementById('errorBox');
    box.textContent = '❌ ' + msg;
    box.classList.add('visible');
    document.getElementById('progressCard').classList.remove('visible');
    document.getElementById('generateBtn').disabled = false;
    if (pollInterval) { clearInterval(pollInterval); pollInterval = null; }
  }

  function setProgress(pct, sub, eta) {
    document.getElementById('progressBar').style.width = pct + '%';
    if (sub) document.getElementById('progressSub').textContent = sub;
    if (eta) document.getElementById('progressEta').textContent = eta;
  }

  function showResult(videoUrl) {
    document.getElementById('progressCard').classList.remove('visible');
    const card = document.getElementById('resultCard');
    card.classList.add('visible');
    const vid = document.getElementById('resultVideo');
    vid.src = videoUrl;
    const dl = document.getElementById('downloadBtn');
    dl.href = videoUrl;
    document.getElementById('generateBtn').disabled = false;
    if (pollInterval) { clearInterval(pollInterval); pollInterval = null; }
  }

  function pollStatus() {
    if (!taskId) return;
    const elapsed = Math.floor((Date.now() - pollStart) / 1000);
    const pct = Math.min(90, 10 + elapsed * 0.4);
    setProgress(pct, 'Processing... (' + elapsed + 's elapsed)', 'Generation usually takes 2–5 minutes');

    fetch('/api/status/' + taskId)
      .then(r => r.json())
      .then(data => {
        if (data.code !== 0) { showError(data.message || 'API error'); return; }
        const task = data.data;
        const status = task.task_status;
        if (status === 'succeed') {
          const works = task.task_result && task.task_result.videos;
          if (works && works.length > 0) {
            setProgress(100, 'Complete!');
            showResult(works[0].url);
          } else {
            showError('Task succeeded but no video was returned.');
          }
        } else if (status === 'failed') {
          showError('Generation failed: ' + (task.task_status_msg || 'Unknown error'));
        }
      })
      .catch(err => showError('Network error while checking status: ' + err.message));
  }

  document.getElementById('mainForm').addEventListener('submit', async function(e) {
    e.preventDefault();
    document.getElementById('errorBox').classList.remove('visible');
    document.getElementById('resultCard').classList.remove('visible');
    document.getElementById('generateBtn').disabled = true;
    document.getElementById('progressCard').classList.add('visible');
    setProgress(5, 'Uploading files…', 'Please wait');

    const fd = new FormData();
    fd.append('reference_image', imageInput.files[0]);
    fd.append('motion_video', videoInput.files[0]);
    fd.append('prompt', document.getElementById('motionPrompt').value);
    fd.append('model', selectedModel);
    fd.append('duration', selectedDur);

    try {
      const resp = await fetch('/api/generate', { method: 'POST', body: fd });
      const data = await resp.json();
      if (!resp.ok || data.error) {
        showError(data.error || 'Failed to start generation');
        return;
      }
      taskId = data.task_id;
      pollStart = Date.now();
      setProgress(10, 'Task submitted! Waiting for generation…', 'This may take 2–5 minutes');
      pollInterval = setInterval(pollStatus, 5000);
    } catch(err) {
      showError('Network error: ' + err.message);
    }
  });
</script>

</body>
</html>
"""


@app.route("/")
def index():
    has_keys = bool(os.environ.get("KLING_ACCESS_KEY") and os.environ.get("KLING_SECRET_KEY"))
    return render_template_string(HTML, has_keys=has_keys)


@app.route("/api/generate", methods=["POST"])
def generate():
    access_key = os.environ.get("KLING_ACCESS_KEY", "")
    secret_key = os.environ.get("KLING_SECRET_KEY", "")
    if not access_key or not secret_key:
        return jsonify({"error": "Kling API keys are not configured. Please add KLING_ACCESS_KEY and KLING_SECRET_KEY in Secrets."}), 400

    ref_image = request.files.get("reference_image")
    motion_video = request.files.get("motion_video")
    prompt = request.form.get("prompt", "")
    model = request.form.get("model", "kling-v1-6")
    duration = request.form.get("duration", "5")

    if not ref_image:
        return jsonify({"error": "Reference image is required"}), 400
    if not motion_video:
        return jsonify({"error": "Motion video is required"}), 400

    image_bytes = ref_image.read()
    image_b64 = base64.b64encode(image_bytes).decode()

    video_bytes = motion_video.read()
    video_b64 = base64.b64encode(video_bytes).decode()

    now = int(time.time())
    token_payload = {"iss": access_key, "exp": now + 1800, "nbf": now - 5}
    token = jwt.encode(token_payload, secret_key, algorithm="HS256")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }

    payload = {
        "model_name": model,
        "image": image_b64,
        "duration": duration,
        "mode": "std",
        "motion_video": video_b64,
    }
    if prompt:
        payload["prompt"] = prompt

    try:
        resp = requests.post(
            f"{KLING_BASE_URL}/v1/videos/image-to-video",
            json=payload,
            headers=headers,
            timeout=60
        )
        result = resp.json()
    except Exception as e:
        return jsonify({"error": f"Failed to reach Kling API: {str(e)}"}), 500

    if resp.status_code != 200 or result.get("code") != 0:
        msg = result.get("message", f"Kling API error (HTTP {resp.status_code})")
        return jsonify({"error": msg}), 400

    task_id = result["data"]["task_id"]
    return jsonify({"task_id": task_id})


@app.route("/api/status/<task_id>")
def check_status(task_id):
    access_key = os.environ.get("KLING_ACCESS_KEY", "")
    secret_key = os.environ.get("KLING_SECRET_KEY", "")
    if not access_key or not secret_key:
        return jsonify({"code": -1, "message": "API keys not configured"}), 400

    now = int(time.time())
    token_payload = {"iss": access_key, "exp": now + 1800, "nbf": now - 5}
    token = jwt.encode(token_payload, secret_key, algorithm="HS256")
    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = requests.get(
            f"{KLING_BASE_URL}/v1/videos/image-to-video/{task_id}",
            headers=headers,
            timeout=15
        )
        return jsonify(resp.json())
    except Exception as e:
        return jsonify({"code": -1, "message": str(e)}), 500


@app.route("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
