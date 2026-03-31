from flask import Flask, render_template_string
import os

app = Flask(__name__)

HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Deep-Live-Cam</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #0d1117;
            color: #c9d1d9;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 2rem;
        }
        .container {
            max-width: 800px;
            width: 100%;
        }
        .header {
            text-align: center;
            margin-bottom: 3rem;
        }
        .logo {
            font-size: 3rem;
            margin-bottom: 1rem;
        }
        h1 {
            font-size: 2.5rem;
            font-weight: 700;
            color: #f0f6fc;
            margin-bottom: 0.5rem;
        }
        .subtitle {
            color: #8b949e;
            font-size: 1.1rem;
        }
        .card {
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 12px;
            padding: 2rem;
            margin-bottom: 1.5rem;
        }
        .card h2 {
            color: #f0f6fc;
            font-size: 1.2rem;
            margin-bottom: 1rem;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }
        .card p {
            color: #8b949e;
            line-height: 1.6;
            margin-bottom: 0.75rem;
        }
        .card p:last-child { margin-bottom: 0; }
        .badge {
            display: inline-block;
            background: #1f6feb;
            color: #fff;
            padding: 0.2rem 0.6rem;
            border-radius: 20px;
            font-size: 0.75rem;
            font-weight: 600;
        }
        .badge.warning { background: #9e6a03; }
        .code-block {
            background: #0d1117;
            border: 1px solid #30363d;
            border-radius: 8px;
            padding: 1rem;
            font-family: 'Courier New', monospace;
            font-size: 0.9rem;
            color: #79c0ff;
            margin-top: 0.75rem;
            overflow-x: auto;
        }
        .step {
            display: flex;
            gap: 1rem;
            margin-bottom: 1rem;
        }
        .step-num {
            background: #1f6feb;
            color: #fff;
            width: 28px;
            height: 28px;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 0.85rem;
            font-weight: 700;
            flex-shrink: 0;
        }
        .step-content { flex: 1; }
        .step-content strong { color: #f0f6fc; }
        .link {
            color: #58a6ff;
            text-decoration: none;
        }
        .link:hover { text-decoration: underline; }
        .feature-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 1rem;
            margin-top: 1rem;
        }
        .feature {
            background: #0d1117;
            border: 1px solid #30363d;
            border-radius: 8px;
            padding: 1rem;
        }
        .feature-icon { font-size: 1.5rem; margin-bottom: 0.5rem; }
        .feature strong { color: #f0f6fc; display: block; margin-bottom: 0.25rem; }
        .feature span { color: #8b949e; font-size: 0.85rem; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <div class="logo">🎭</div>
            <h1>Deep-Live-Cam</h1>
            <p class="subtitle">Real-time AI face swap &amp; deepfake live camera tool</p>
        </div>

        <div class="card">
            <h2>ℹ️ About This Project <span class="badge warning">Desktop App</span></h2>
            <p>
                Deep-Live-Cam is a powerful desktop application for real-time AI face swapping using a single photo.
                It uses <strong>InsightFace</strong> for face analysis and <strong>ONNX Runtime</strong> for model inference.
            </p>
            <p>
                This application requires a local machine with GPU support (CUDA/DirectML) and camera access.
                It cannot run fully in a browser-based environment.
            </p>
        </div>

        <div class="card">
            <h2>✨ Features</h2>
            <div class="feature-grid">
                <div class="feature">
                    <div class="feature-icon">📸</div>
                    <strong>Single Photo Swap</strong>
                    <span>Swap faces using just one source image</span>
                </div>
                <div class="feature">
                    <div class="feature-icon">📹</div>
                    <strong>Live Camera</strong>
                    <span>Real-time face swap on webcam feed</span>
                </div>
                <div class="feature">
                    <div class="feature-icon">🎬</div>
                    <strong>Video Processing</strong>
                    <span>Apply face swap to video files</span>
                </div>
                <div class="feature">
                    <div class="feature-icon">🔒</div>
                    <strong>NSFW Filter</strong>
                    <span>Built-in content safety filtering</span>
                </div>
                <div class="feature">
                    <div class="feature-icon">💻</div>
                    <strong>GPU Accelerated</strong>
                    <span>CUDA & DirectML support</span>
                </div>
                <div class="feature">
                    <div class="feature-icon">🌍</div>
                    <strong>Multi-language</strong>
                    <span>Localized UI support</span>
                </div>
            </div>
        </div>

        <div class="card">
            <h2>🚀 How to Run Locally</h2>
            <div class="step">
                <div class="step-num">1</div>
                <div class="step-content">
                    <strong>Clone the repository</strong>
                    <div class="code-block">git clone https://github.com/hacksider/Deep-Live-Cam.git<br>cd Deep-Live-Cam</div>
                </div>
            </div>
            <div class="step">
                <div class="step-num">2</div>
                <div class="step-content">
                    <strong>Install dependencies</strong>
                    <div class="code-block">pip install -r requirements.txt</div>
                </div>
            </div>
            <div class="step">
                <div class="step-num">3</div>
                <div class="step-content">
                    <strong>Download required AI models</strong>
                    <p>Place ONNX model files in the <code>models/</code> directory. See the README for links.</p>
                </div>
            </div>
            <div class="step">
                <div class="step-num">4</div>
                <div class="step-content">
                    <strong>Run the application</strong>
                    <div class="code-block">python run.py --execution-provider cuda</div>
                </div>
            </div>
        </div>

        <div class="card">
            <h2>🔗 Resources</h2>
            <p>
                Upstream repository:
                <a class="link" href="https://github.com/hacksider/Deep-Live-Cam" target="_blank">
                    github.com/hacksider/Deep-Live-Cam
                </a>
            </p>
            <p>
                This project includes Windows installation scripts (<code>.bat</code> files) and
                a pre-built InsightFace wheel for easier local setup on Windows.
            </p>
        </div>
    </div>
</body>
</html>
"""

@app.route("/")
def index():
    return render_template_string(HTML)

@app.route("/health")
def health():
    return {"status": "ok"}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
