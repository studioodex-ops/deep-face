"""
AI Motion Control Studio — Kling 3.0 style, 100% free.
Flask server with full canvas UI: brush masking, trajectory arrows, camera controls.
"""

import os, json, uuid, threading, base64, time, io
from flask import Flask, request, jsonify, send_file, Response

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

JOBS = {}
JOBS_LOCK = threading.Lock()
JOBS_DIR = "jobs"
os.makedirs(JOBS_DIR, exist_ok=True)

def new_job():
    jid = str(uuid.uuid4())[:8]
    with JOBS_LOCK:
        JOBS[jid] = {"status": "pending", "progress": 0, "message": "Queued…", "video_b64": None}
    return jid

def update_job(jid, **kw):
    with JOBS_LOCK:
        JOBS[jid].update(kw)

def get_job(jid):
    with JOBS_LOCK:
        return dict(JOBS.get(jid, {}))

# ── HTML ──────────────────────────────────────────────────────────────────────
HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AI Motion Control Studio</title>
<style>
:root{
  --bg:#07070f;--panel:#0e0e1c;--card:#13131f;--border:#1e1e35;
  --accent:#7c3aed;--accent2:#a855f7;--green:#22c55e;--red:#ef4444;
  --text:#e2e2f0;--muted:#6b6b8a;
  --obj1:#f59e0b;--obj2:#3b82f6;--obj3:#10b981;--obj4:#ec4899;--obj5:#f97316;--obj6:#8b5cf6;
}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font-family:'Segoe UI',system-ui,sans-serif;
     height:100vh;display:flex;flex-direction:column;overflow:hidden}

/* ── TOP BAR ── */
.topbar{display:flex;align-items:center;gap:12px;padding:8px 16px;
        background:var(--panel);border-bottom:1px solid var(--border);flex-shrink:0}
.logo{font-size:1.1rem;font-weight:700;background:linear-gradient(135deg,var(--accent2),#60a5fa);
      -webkit-background-clip:text;-webkit-text-fill-color:transparent}
.logo-sub{font-size:.72rem;color:var(--muted);margin-top:1px}
.free-badge{background:var(--green);color:#000;font-size:.62rem;font-weight:700;
            padding:2px 7px;border-radius:99px;margin-left:4px}
.topbar-right{margin-left:auto;display:flex;gap:8px;align-items:center}
.upload-img-btn{background:var(--accent);color:#fff;border:none;padding:6px 16px;
                border-radius:8px;cursor:pointer;font-size:.82rem;font-weight:600;transition:.15s}
.upload-img-btn:hover{background:var(--accent2)}
#fileInput{display:none}

/* ── MAIN LAYOUT ── */
.workspace{display:flex;flex:1;overflow:hidden}

/* ── LEFT TOOLS ── */
.tools{width:60px;background:var(--panel);border-right:1px solid var(--border);
       display:flex;flex-direction:column;align-items:center;padding:12px 0;gap:6px;flex-shrink:0}
.tool-btn{width:42px;height:42px;border-radius:10px;border:1px solid var(--border);
          background:var(--card);color:var(--muted);cursor:pointer;
          display:flex;align-items:center;justify-content:center;font-size:1.1rem;
          transition:.15s;position:relative}
.tool-btn:hover{border-color:var(--accent2);color:var(--text)}
.tool-btn.active{background:var(--accent);border-color:var(--accent);color:#fff;
                 box-shadow:0 0 12px #7c3aed88}
.tool-sep{width:32px;height:1px;background:var(--border);margin:4px 0}
.tool-tip{position:absolute;left:52px;background:#1a1a2e;border:1px solid var(--border);
          padding:4px 10px;border-radius:6px;font-size:.75rem;white-space:nowrap;
          pointer-events:none;opacity:0;transition:.15s;z-index:100}
.tool-btn:hover .tool-tip{opacity:1}

/* ── CANVAS AREA ── */
.canvas-wrap{flex:1;display:flex;align-items:center;justify-content:center;
             background:var(--bg);overflow:hidden;position:relative}
.canvas-container{position:relative;display:inline-block;cursor:crosshair}
#baseCanvas,#maskCanvas,#pathCanvas{position:absolute;top:0;left:0}
#baseCanvas{position:relative;z-index:1;display:block}
#maskCanvas{z-index:2;pointer-events:none}
#pathCanvas{z-index:3}
.empty-state{display:flex;flex-direction:column;align-items:center;gap:16px;color:var(--muted)}
.empty-state .icon{font-size:4rem;opacity:.3}
.empty-state p{font-size:.9rem}
.empty-state button{background:var(--accent);color:#fff;border:none;padding:10px 24px;
                    border-radius:10px;cursor:pointer;font-size:.9rem;font-weight:600}

/* ── RIGHT PANEL ── */
.right-panel{width:280px;background:var(--panel);border-left:1px solid var(--border);
             display:flex;flex-direction:column;overflow-y:auto;flex-shrink:0}
.rp-section{padding:14px;border-bottom:1px solid var(--border)}
.rp-title{font-size:.7rem;font-weight:700;text-transform:uppercase;letter-spacing:.08em;
          color:var(--muted);margin-bottom:10px}
label{font-size:.78rem;color:var(--muted);display:block;margin-bottom:4px}

/* brush size */
.brush-row{display:flex;align-items:center;gap:10px}
#brushSizeSlider{flex:1;accent-color:var(--accent)}
#brushSizeVal{font-size:.78rem;color:var(--text);min-width:28px;text-align:right}

/* object list */
.obj-list{display:flex;flex-direction:column;gap:6px}
.obj-item{display:flex;align-items:center;gap:8px;padding:7px 10px;border-radius:8px;
          background:var(--card);border:1px solid var(--border);cursor:pointer;transition:.15s}
.obj-item.active{border-color:var(--accent)}
.obj-dot{width:14px;height:14px;border-radius:50%;flex-shrink:0}
.obj-name{flex:1;font-size:.78rem}
.obj-del{background:none;border:none;color:var(--muted);cursor:pointer;padding:0;font-size:.9rem;line-height:1}
.obj-del:hover{color:var(--red)}
.add-obj-btn{background:none;border:1px dashed var(--border);color:var(--muted);
             padding:6px;border-radius:8px;cursor:pointer;font-size:.75rem;
             width:100%;text-align:center;transition:.15s}
.add-obj-btn:hover{border-color:var(--accent2);color:var(--text)}

/* speed */
.speed-row{display:flex;gap:6px;flex-wrap:wrap}
.speed-btn{flex:1;min-width:50px;padding:5px 0;border-radius:7px;border:1px solid var(--border);
           background:var(--card);color:var(--muted);font-size:.75rem;cursor:pointer;transition:.15s;text-align:center}
.speed-btn.active{background:var(--accent);border-color:var(--accent);color:#fff}

/* camera */
.cam-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.cam-item label{margin-bottom:2px}
.cam-item input[type=range]{width:100%;accent-color:var(--accent);margin-top:2px}
.cam-val{font-size:.7rem;color:var(--accent2);text-align:right}

/* prompt */
textarea{width:100%;background:var(--card);border:1px solid var(--border);color:var(--text);
         border-radius:8px;padding:8px;font-size:.78rem;resize:vertical;font-family:inherit;
         min-height:60px}
textarea:focus{outline:none;border-color:var(--accent)}
textarea.neg{border-color:#ef444444}
textarea.neg:focus{border-color:var(--red)}

/* duration */
.dur-row{display:flex;gap:6px}
.dur-btn{flex:1;padding:5px 0;border-radius:7px;border:1px solid var(--border);
         background:var(--card);color:var(--muted);font-size:.75rem;cursor:pointer;text-align:center;transition:.15s}
.dur-btn.active{background:var(--accent);border-color:var(--accent);color:#fff}

/* generate */
.gen-section{padding:14px}
.btn-gen{width:100%;padding:12px;background:linear-gradient(135deg,var(--accent),#6d28d9);
         color:#fff;border:none;border-radius:10px;font-size:.95rem;font-weight:700;
         cursor:pointer;transition:.2s;letter-spacing:.03em}
.btn-gen:hover{filter:brightness(1.15);transform:translateY(-1px)}
.btn-gen:disabled{opacity:.5;cursor:not-allowed;transform:none}

/* progress */
.progress-wrap{padding:14px;display:none}
.prog-bar-bg{background:var(--card);border-radius:99px;height:8px;overflow:hidden}
.prog-bar{height:100%;background:linear-gradient(90deg,var(--accent),var(--accent2));
          border-radius:99px;transition:width .4s}
.prog-msg{font-size:.75rem;color:var(--muted);margin-top:6px}

/* result */
.result-section{padding:14px;display:none}
video{width:100%;border-radius:10px;border:1px solid var(--border)}
.dl-btn{display:block;width:100%;text-align:center;margin-top:8px;padding:8px;
        background:var(--green);color:#000;border-radius:8px;font-weight:700;
        font-size:.8rem;text-decoration:none}

/* path mode hint */
.path-hint{position:absolute;bottom:12px;left:50%;transform:translateX(-50%);
           background:#0008;border:1px solid var(--border);padding:6px 14px;
           border-radius:99px;font-size:.75rem;color:var(--text);pointer-events:none;display:none}
</style>
</head>
<body>

<!-- TOP BAR -->
<div class="topbar">
  <div>
    <div class="logo">🎬 AI Motion Control Studio <span class="free-badge">FREE</span></div>
    <div class="logo-sub">Brush-mask a subject → draw trajectory → generate motion video</div>
  </div>
  <div class="topbar-right">
    <button class="upload-img-btn" onclick="document.getElementById('fileInput').click()">
      📁 Upload Image
    </button>
    <input type="file" id="fileInput" accept="image/*" onchange="loadImage(this)">
  </div>
</div>

<!-- WORKSPACE -->
<div class="workspace">

  <!-- LEFT TOOLS -->
  <div class="tools">
    <button class="tool-btn active" id="toolBrush" onclick="setTool('brush')" title="Brush">
      🖌️<div class="tool-tip">Brush (B)</div>
    </button>
    <button class="tool-btn" id="toolEraser" onclick="setTool('eraser')">
      🧹<div class="tool-tip">Eraser (E)</div>
    </button>
    <div class="tool-sep"></div>
    <button class="tool-btn" id="toolPath" onclick="setTool('path')">
      ➡️<div class="tool-tip">Draw Path (P)</div>
    </button>
    <div class="tool-sep"></div>
    <button class="tool-btn" onclick="undoLast()" title="Undo">
      ↩️<div class="tool-tip">Undo (Ctrl+Z)</div>
    </button>
    <button class="tool-btn" onclick="clearMask()" title="Clear Mask">
      🗑️<div class="tool-tip">Clear Mask</div>
    </button>
    <button class="tool-btn" onclick="clearPaths()" title="Clear Paths">
      ✖️<div class="tool-tip">Clear Paths</div>
    </button>
  </div>

  <!-- CANVAS AREA -->
  <div class="canvas-wrap" id="canvasWrap">
    <div id="emptyState" class="empty-state">
      <div class="icon">🖼️</div>
      <p>Upload an image to get started</p>
      <button onclick="document.getElementById('fileInput').click()">Upload Image</button>
    </div>
    <div class="canvas-container" id="canvasContainer" style="display:none">
      <canvas id="baseCanvas"></canvas>
      <canvas id="maskCanvas"></canvas>
      <canvas id="pathCanvas"></canvas>
      <div class="path-hint" id="pathHint">Click to start trajectory · Release to finish arrow</div>
    </div>
  </div>

  <!-- RIGHT PANEL -->
  <div class="right-panel">

    <!-- BRUSH -->
    <div class="rp-section">
      <div class="rp-title">🖌️ Brush Size</div>
      <div class="brush-row">
        <input type="range" id="brushSizeSlider" min="5" max="120" value="30"
               oninput="brushSize=+this.value;document.getElementById('brushSizeVal').textContent=this.value">
        <span id="brushSizeVal">30</span>
      </div>
    </div>

    <!-- OBJECTS -->
    <div class="rp-section">
      <div class="rp-title">🎯 Objects / Layers</div>
      <div class="obj-list" id="objList"></div>
      <button class="add-obj-btn" onclick="addObject()" style="margin-top:8px">+ Add Object</button>
    </div>

    <!-- SPEED -->
    <div class="rp-section">
      <div class="rp-title">⚡ Motion Speed</div>
      <div class="speed-row">
        <div class="speed-btn" onclick="setSpeed(0.5,this)">0.5×</div>
        <div class="speed-btn active" onclick="setSpeed(1,this)">1×</div>
        <div class="speed-btn" onclick="setSpeed(1.5,this)">1.5×</div>
        <div class="speed-btn" onclick="setSpeed(2,this)">2×</div>
      </div>
    </div>

    <!-- CAMERA -->
    <div class="rp-section">
      <div class="rp-title">🎥 Camera Motion</div>
      <div class="cam-grid">
        <div class="cam-item">
          <label>Pan ←→</label>
          <input type="range" min="-1" max="1" step="0.05" value="0" id="camPan"
                 oninput="document.getElementById('camPanVal').textContent=parseFloat(this.value).toFixed(2)">
          <div class="cam-val" id="camPanVal">0.00</div>
        </div>
        <div class="cam-item">
          <label>Tilt ↑↓</label>
          <input type="range" min="-1" max="1" step="0.05" value="0" id="camTilt"
                 oninput="document.getElementById('camTiltVal').textContent=parseFloat(this.value).toFixed(2)">
          <div class="cam-val" id="camTiltVal">0.00</div>
        </div>
        <div class="cam-item">
          <label>Zoom 🔍</label>
          <input type="range" min="-0.5" max="0.5" step="0.02" value="0" id="camZoom"
                 oninput="document.getElementById('camZoomVal').textContent=parseFloat(this.value).toFixed(2)">
          <div class="cam-val" id="camZoomVal">0.00</div>
        </div>
        <div class="cam-item">
          <label>Roll ↻</label>
          <input type="range" min="-1" max="1" step="0.05" value="0" id="camRoll"
                 oninput="document.getElementById('camRollVal').textContent=parseFloat(this.value).toFixed(2)">
          <div class="cam-val" id="camRollVal">0.00</div>
        </div>
      </div>
    </div>

    <!-- PROMPT -->
    <div class="rp-section">
      <div class="rp-title">💬 Prompt</div>
      <label>Describe the motion</label>
      <textarea id="prompt" placeholder="e.g. person walking forward confidently, smooth motion"></textarea>
      <label style="margin-top:8px">Negative prompt</label>
      <textarea class="neg" id="negPrompt" placeholder="distorted, blurry, bad anatomy"></textarea>
    </div>

    <!-- DURATION -->
    <div class="rp-section">
      <div class="rp-title">⏱️ Duration</div>
      <div class="dur-row">
        <div class="dur-btn active" onclick="setDuration(3,this)">3s</div>
        <div class="dur-btn" onclick="setDuration(5,this)">5s</div>
        <div class="dur-btn" onclick="setDuration(8,this)">8s</div>
        <div class="dur-btn" onclick="setDuration(10,this)">10s</div>
      </div>
    </div>

    <!-- GENERATE -->
    <div class="gen-section">
      <button class="btn-gen" id="genBtn" onclick="generate()">✨ Generate Video</button>
    </div>

    <div class="progress-wrap" id="progressWrap">
      <div class="prog-bar-bg"><div class="prog-bar" id="progBar" style="width:0%"></div></div>
      <div class="prog-msg" id="progMsg">Starting…</div>
    </div>

    <div class="result-section" id="resultSection">
      <div class="rp-title">🎬 Result</div>
      <video id="resultVideo" controls loop autoplay muted></video>
      <a id="dlLink" class="dl-btn" download="motion_video.mp4">⬇️ Download MP4</a>
    </div>

  </div>
</div>

<script>
// ── State ─────────────────────────────────────────────────────────────────────
let tool = "brush";
let brushSize = 30;
let motionSpeed = 1.0;
let duration = 3;
let imgNatW = 0, imgNatH = 0;
let displayScale = 1;
let isDrawing = false;
let pathStart = null;
let paths = [];        // [{objIdx, x1,y1,x2,y2}]
let maskHistory = [];

const OBJ_COLORS = ["#f59e0b","#3b82f6","#10b981","#ec4899","#f97316","#8b5cf6"];
let objects = [{name:"Object 1", color:OBJ_COLORS[0]}];
let activeObjIdx = 0;

const baseCanvas = document.getElementById("baseCanvas");
const maskCanvas = document.getElementById("maskCanvas");
const pathCanvas = document.getElementById("pathCanvas");
const bCtx = baseCanvas.getContext("2d");
const mCtx = maskCanvas.getContext("2d");
const pCtx = pathCanvas.getContext("2d");

let baseImage = null;

// ── Image loading ─────────────────────────────────────────────────────────────
function loadImage(input){
  const file = input.files[0];
  if(!file) return;
  const reader = new FileReader();
  reader.onload = e => {
    const img = new Image();
    img.onload = () => {
      baseImage = img;
      imgNatW = img.naturalWidth;
      imgNatH = img.naturalHeight;
      setupCanvases();
    };
    img.src = e.target.result;
  };
  reader.readAsDataURL(file);
  // reset input so same file can be re-loaded
  input.value = "";
}

function setupCanvases(){
  const wrap = document.getElementById("canvasWrap");
  const maxW = wrap.clientWidth - 40;
  const maxH = wrap.clientHeight - 40;
  displayScale = Math.min(maxW / imgNatW, maxH / imgNatH, 1);
  const dw = Math.round(imgNatW * displayScale);
  const dh = Math.round(imgNatH * displayScale);

  [baseCanvas, maskCanvas, pathCanvas].forEach(c => {
    c.width = dw; c.height = dh;
    c.style.width  = dw + "px";
    c.style.height = dh + "px";
  });

  bCtx.drawImage(baseImage, 0, 0, dw, dh);
  mCtx.clearRect(0,0,dw,dh);
  pCtx.clearRect(0,0,dw,dh);
  paths = [];
  maskHistory = [];

  document.getElementById("emptyState").style.display = "none";
  document.getElementById("canvasContainer").style.display = "inline-block";

  bindCanvasEvents();
}

// ── Tool switching ────────────────────────────────────────────────────────────
function setTool(t){
  tool = t;
  ["toolBrush","toolEraser","toolPath"].forEach(id => document.getElementById(id)?.classList.remove("active"));
  const map = {brush:"toolBrush",eraser:"toolEraser",path:"toolPath"};
  document.getElementById(map[t])?.classList.add("active");
  pathCanvas.style.cursor = t === "path" ? "crosshair" : "none";
  document.getElementById("pathHint").style.display = t === "path" ? "block" : "none";
}

// keyboard shortcuts
document.addEventListener("keydown", e => {
  if(e.target.tagName === "TEXTAREA") return;
  if(e.key === "b") setTool("brush");
  if(e.key === "e") setTool("eraser");
  if(e.key === "p") setTool("path");
  if(e.ctrlKey && e.key === "z"){ e.preventDefault(); undoLast(); }
});

// ── Object management ─────────────────────────────────────────────────────────
function renderObjList(){
  const list = document.getElementById("objList");
  list.innerHTML = "";
  objects.forEach((obj, i) => {
    const el = document.createElement("div");
    el.className = "obj-item" + (i === activeObjIdx ? " active" : "");
    el.innerHTML = `
      <div class="obj-dot" style="background:${obj.color}"></div>
      <div class="obj-name">${obj.name}</div>
      <button class="obj-del" onclick="deleteObj(${i});event.stopPropagation()">✕</button>`;
    el.onclick = () => { activeObjIdx = i; renderObjList(); };
    list.appendChild(el);
  });
}

function addObject(){
  if(objects.length >= 6) return;
  const idx = objects.length;
  objects.push({name:`Object ${idx+1}`, color:OBJ_COLORS[idx % OBJ_COLORS.length]});
  activeObjIdx = idx;
  renderObjList();
}

function deleteObj(i){
  objects.splice(i,1);
  paths = paths.filter(p => p.objIdx !== i).map(p => ({...p, objIdx: p.objIdx > i ? p.objIdx-1 : p.objIdx}));
  activeObjIdx = Math.max(0, Math.min(activeObjIdx, objects.length-1));
  renderObjList();
  redrawPaths();
}

renderObjList();

// ── Speed & Duration ──────────────────────────────────────────────────────────
function setSpeed(v, el){
  motionSpeed = v;
  document.querySelectorAll(".speed-btn").forEach(b => b.classList.remove("active"));
  el.classList.add("active");
}
function setDuration(v, el){
  duration = v;
  document.querySelectorAll(".dur-btn").forEach(b => b.classList.remove("active"));
  el.classList.add("active");
}

// ── Canvas drawing ─────────────────────────────────────────────────────────────
function bindCanvasEvents(){
  pathCanvas.onmousedown = onMouseDown;
  pathCanvas.onmousemove = onMouseMove;
  pathCanvas.onmouseup   = onMouseUp;
  pathCanvas.onmouseleave = () => { isDrawing = false; };

  // touch
  pathCanvas.addEventListener("touchstart", e => { e.preventDefault(); onMouseDown(touchToMouse(e)); }, {passive:false});
  pathCanvas.addEventListener("touchmove",  e => { e.preventDefault(); onMouseMove(touchToMouse(e)); }, {passive:false});
  pathCanvas.addEventListener("touchend",   e => { e.preventDefault(); onMouseUp(touchToMouse(e));   }, {passive:false});
}

function touchToMouse(e){
  const t = e.touches[0] || e.changedTouches[0];
  return {clientX:t.clientX, clientY:t.clientY, buttons:1};
}

function getPos(e){
  const r = pathCanvas.getBoundingClientRect();
  return {x: e.clientX - r.left, y: e.clientY - r.top};
}

function onMouseDown(e){
  isDrawing = true;
  const {x,y} = getPos(e);
  if(tool === "path"){
    pathStart = {x,y};
  } else {
    saveMaskSnapshot();
    paintBrush(x,y);
  }
}

function onMouseMove(e){
  if(!isDrawing) return;
  const {x,y} = getPos(e);
  if(tool === "path"){
    redrawPaths();
    if(pathStart) drawArrowPreview(pathStart.x, pathStart.y, x, y);
  } else {
    paintBrush(x,y);
  }
}

function onMouseUp(e){
  if(!isDrawing) return;
  isDrawing = false;
  if(tool === "path" && pathStart){
    const {x,y} = getPos(e);
    const dx = x - pathStart.x, dy = y - pathStart.y;
    if(Math.sqrt(dx*dx+dy*dy) > 10){
      paths.push({objIdx:activeObjIdx, x1:pathStart.x,y1:pathStart.y,x2:x,y2:y});
    }
    pathStart = null;
    redrawPaths();
  }
}

// ── Mask painting ─────────────────────────────────────────────────────────────
function paintBrush(x,y){
  const color = objects[activeObjIdx]?.color || "#f59e0b";
  mCtx.globalCompositeOperation = tool === "eraser" ? "destination-out" : "source-over";
  mCtx.beginPath();
  mCtx.arc(x,y, brushSize/2, 0, Math.PI*2);
  if(tool === "eraser"){
    mCtx.fill();
  } else {
    mCtx.fillStyle = color + "99"; // ~60% opacity
    mCtx.fill();
  }
  mCtx.globalCompositeOperation = "source-over";
}

function saveMaskSnapshot(){
  maskHistory.push(mCtx.getImageData(0,0,maskCanvas.width,maskCanvas.height));
  if(maskHistory.length > 30) maskHistory.shift();
}

function undoLast(){
  if(maskHistory.length === 0) return;
  mCtx.putImageData(maskHistory.pop(), 0,0);
}

function clearMask(){
  saveMaskSnapshot();
  mCtx.clearRect(0,0,maskCanvas.width,maskCanvas.height);
}

function clearPaths(){
  paths = [];
  redrawPaths();
}

// ── Path drawing ──────────────────────────────────────────────────────────────
function redrawPaths(){
  pCtx.clearRect(0,0,pathCanvas.width,pathCanvas.height);
  paths.forEach(p => {
    const color = objects[p.objIdx]?.color || "#ffffff";
    drawArrow(pCtx, p.x1,p.y1,p.x2,p.y2,color,2.5,true);
  });
}

function drawArrowPreview(x1,y1,x2,y2){
  const color = objects[activeObjIdx]?.color || "#ffffff";
  drawArrow(pCtx,x1,y1,x2,y2,color,2,false);
}

function drawArrow(ctx,x1,y1,x2,y2,color,width,shadow){
  const dx = x2-x1, dy = y2-y1;
  const len = Math.sqrt(dx*dx+dy*dy);
  if(len<2) return;
  const angle = Math.atan2(dy,dx);
  const hw = Math.min(18, len*0.3);

  ctx.save();
  if(shadow){
    ctx.shadowColor=color+"88"; ctx.shadowBlur=8;
  }
  ctx.strokeStyle=color; ctx.lineWidth=width; ctx.lineCap="round";

  // line with dashes
  ctx.setLineDash([8,5]);
  ctx.beginPath();
  ctx.moveTo(x1,y1);
  ctx.lineTo(x2 - hw*0.8*Math.cos(angle), y2 - hw*0.8*Math.sin(angle));
  ctx.stroke();
  ctx.setLineDash([]);

  // arrowhead
  ctx.fillStyle=color;
  ctx.beginPath();
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2-hw*Math.cos(angle-0.45), y2-hw*Math.sin(angle-0.45));
  ctx.lineTo(x2-hw*Math.cos(angle+0.45), y2-hw*Math.sin(angle+0.45));
  ctx.closePath();
  ctx.fill();

  // start dot
  ctx.beginPath();
  ctx.arc(x1,y1,5,0,Math.PI*2);
  ctx.fill();

  ctx.restore();
}

// ── Generate ──────────────────────────────────────────────────────────────────
async function generate(){
  if(!baseImage){ alert("Please upload an image first."); return; }

  // build full-resolution mask
  const maskFull = document.createElement("canvas");
  maskFull.width = imgNatW; maskFull.height = imgNatH;
  const mf = maskFull.getContext("2d");
  mf.drawImage(maskCanvas, 0,0, maskCanvas.width,maskCanvas.height, 0,0,imgNatW,imgNatH);
  // convert to binary B&W mask
  const id = mf.getImageData(0,0,imgNatW,imgNatH);
  for(let i=0;i<id.data.length;i+=4){
    const a=id.data[i+3];
    id.data[i]=id.data[i+1]=id.data[i+2]=a>64?255:0;
    id.data[i+3]=255;
  }
  mf.putImageData(id,0,0);

  // full-res base image
  const baseFull = document.createElement("canvas");
  baseFull.width=imgNatW; baseFull.height=imgNatH;
  baseFull.getContext("2d").drawImage(baseImage,0,0,imgNatW,imgNatH);

  // scale trajectory vectors to natural image coords
  const scaledVectors = paths.map(p=>({
    x1: Math.round(p.x1/displayScale),
    y1: Math.round(p.y1/displayScale),
    x2: Math.round(p.x2/displayScale),
    y2: Math.round(p.y2/displayScale),
    objIdx: p.objIdx,
    speed_mul: 1.0,
    label: objects[p.objIdx]?.name,
    color: objects[p.objIdx]?.color,
  }));

  const payload = {
    base_image:  baseFull.toDataURL("image/png"),
    mask_image:  maskFull.toDataURL("image/png"),
    motion_vectors: scaledVectors,
    camera_motion: {
      pan:  parseFloat(document.getElementById("camPan").value),
      tilt: parseFloat(document.getElementById("camTilt").value),
      zoom: parseFloat(document.getElementById("camZoom").value),
      roll: parseFloat(document.getElementById("camRoll").value),
      speed: motionSpeed,
    },
    prompt: document.getElementById("prompt").value,
    negative_prompt: document.getElementById("negPrompt").value,
    duration: duration,
    fps: 24,
  };

  // UI
  document.getElementById("genBtn").disabled=true;
  document.getElementById("progressWrap").style.display="block";
  document.getElementById("resultSection").style.display="none";
  setProgress(0,"Submitting job…");

  try {
    const resp = await fetch("/api/generate",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify(payload)
    });
    const {job_id,error} = await resp.json();
    if(error) throw new Error(error);
    pollJob(job_id);
  } catch(err){
    setProgress(0,"Error: "+err.message);
    document.getElementById("genBtn").disabled=false;
  }
}

function setProgress(pct,msg){
  document.getElementById("progBar").style.width=pct+"%";
  document.getElementById("progMsg").textContent=msg||"";
}

async function pollJob(jid){
  try{
    const r = await fetch("/api/job/"+jid);
    const d = await r.json();
    setProgress(Math.round((d.progress||0)*100), d.message||"Processing…");
    if(d.status==="done"){
      showResult(d.video_b64);
      document.getElementById("genBtn").disabled=false;
    } else if(d.status==="error"){
      setProgress(0,"❌ "+d.message);
      document.getElementById("genBtn").disabled=false;
    } else {
      setTimeout(()=>pollJob(jid),1500);
    }
  } catch(e){
    setTimeout(()=>pollJob(jid),2500);
  }
}

function showResult(b64){
  const section = document.getElementById("resultSection");
  section.style.display="block";
  const video = document.getElementById("resultVideo");
  const dataUrl = "data:video/mp4;base64,"+b64;
  video.src = dataUrl;
  document.getElementById("dlLink").href = dataUrl;
}
</script>
</body>
</html>
"""


@app.route("/")
def index():
    return HTML


@app.route("/api/generate", methods=["POST"])
def api_generate():
    data = request.get_json(force=True)
    if not data or "base_image" not in data:
        return jsonify(error="Missing base_image"), 400
    jid = new_job()
    t = threading.Thread(target=run_job, args=(jid, data), daemon=True)
    t.start()
    return jsonify(job_id=jid)


def run_job(jid, data):
    try:
        update_job(jid, status="running", progress=0.02, message="Loading engine…")
        from motion_engine import generate_video

        def progress_cb(p):
            update_job(jid, progress=0.05 + p * 0.92,
                       message=f"Rendering frames… {int(p*100)}%")

        update_job(jid, progress=0.04, message="Generating video frames…")
        video_bytes = generate_video(
            base_image_b64  = data["base_image"],
            mask_b64        = data.get("mask_image",""),
            vectors         = data.get("motion_vectors",[]),
            camera          = data.get("camera_motion",{}),
            duration        = int(data.get("duration", 5)),
            fps             = int(data.get("fps", 24)),
            progress_cb     = progress_cb,
        )

        video_b64 = base64.b64encode(video_bytes).decode()
        update_job(jid, status="done", progress=1.0,
                   message="Done!", video_b64=video_b64)
    except Exception as e:
        import traceback
        traceback.print_exc()
        update_job(jid, status="error", message=str(e))


@app.route("/api/job/<jid>")
def api_job(jid):
    j = get_job(jid)
    if not j:
        return jsonify(error="Not found"), 404
    return jsonify(j)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
