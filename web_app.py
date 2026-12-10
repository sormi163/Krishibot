"""
RICE ROVER - one dashboard for everything
=========================================================
  ESP32-S3 + OV3660  -> live video (MJPEG, port 81)
  Python + OpenCV    -> reads the camera ONCE, keeps the latest frame
  PyTorch ViT        -> rice disease prediction on that frame
  ESP32 rover        -> driving, sensors, pump, seed servo
                        (this app talks to the rover for you)
  Flask              -> ONE web page for phone and laptop

IMPORTANT NETWORK RULE
  The computer running this file, the ESP32-S3 camera and the rover
  ESP32 must all be on the SAME Wi-Fi network (same router/hotspot).
  Your two sketches currently join different networks, so change the
  Wi-Fi name/password in one of them to match the other.
=========================================================
"""

import hmac
import os
import time
import threading

import cv2
import torch
import timm
import requests
import torch.nn as nn

from pathlib import Path
from flask import Flask, Response, jsonify, request
from torchvision import transforms


# ==========================================================
# 1. CONFIGURATION  (edit here, or set environment variables)
# ==========================================================

BASE_DIR = Path(__file__).resolve().parent

MODEL_PATH = BASE_DIR / "rice_vit_final.pth"

# --- Camera ESP32-S3 ---
CAM_IP = os.environ.get("CAM_IP", "10.196.89.11")
STREAM_URL = f"http://{CAM_IP}:81/stream"
FLIP_URL = f"http://{CAM_IP}/flip"

# --- Rover ESP32 (the 30-pin DevKit running finalesp.ino) ---
# Use the IP printed in the rover's Serial Monitor ("Dashboard: http://...").
ROVER_IP = os.environ.get("ROVER_IP", "10.196.89.12")
ROVER_BASE = f"http://{ROVER_IP}"
ROVER_AUTH = (
    os.environ.get("ROVER_USER", "admin"),      # DASH_USER in finalesp.ino
    os.environ.get("ROVER_PASS", "agri2026"),   # DASH_PASS in finalesp.ino
)

# --- Login for THIS dashboard (anyone on your Wi-Fi could drive the
#     rover otherwise). Set AUTH_ENABLED = False to turn it off. ---
AUTH_ENABLED = True
DASH_USER = os.environ.get("DASH_USER", "admin")
DASH_PASS = os.environ.get("DASH_PASS", "agri2026")

HOST = "0.0.0.0"
PORT = 5000

# AI prediction interval: seconds
PREDICTION_INTERVAL = 0.6

# Rover status is polled this often (seconds). The rover is polled
# once here and shared with every phone/laptop, so many viewers
# do not overload the small ESP32 web server.
ROVER_POLL_INTERVAL = 1.0
ROVER_STALE_SECONDS = 4.0

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)

torch.set_num_threads(
    max(1, min(4, os.cpu_count() or 2))
)

app = Flask(__name__)

print("=" * 55)
print("RICE ROVER DASHBOARD")
print("=" * 55)
print("Device:", DEVICE)


# ==========================================================
# 2. LOAD CHECKPOINT
# ==========================================================

if not MODEL_PATH.exists():
    raise FileNotFoundError(
        f"Model not found: {MODEL_PATH}"
    )

checkpoint = torch.load(
    MODEL_PATH,
    map_location=DEVICE,
    weights_only=True
)

CLASS_NAMES = checkpoint["class_names"]
IMG_SIZE = int(checkpoint["img_size"])

mean = checkpoint["mean"]
std = checkpoint["std"]

if torch.is_tensor(mean):
    mean = mean.tolist()

if torch.is_tensor(std):
    std = std.tolist()

print("Classes:", CLASS_NAMES)


# ==========================================================
# 3. ViT MODEL ARCHITECTURE (unchanged)
# ==========================================================

def build_vit(num_classes):

    backbone = timm.create_model(
        "vit_base_patch16_224",
        pretrained=False,
        num_classes=0
    )

    feature_dim = backbone.num_features

    model = nn.Sequential(
        backbone,
        nn.LayerNorm(feature_dim),
        nn.Dropout(p=0.4),
        nn.Linear(feature_dim, 256),
        nn.GELU(),
        nn.Dropout(p=0.3),
        nn.Linear(256, num_classes)
    )

    return model


model = build_vit(len(CLASS_NAMES)).to(DEVICE)

model.load_state_dict(
    checkpoint["model_state_dict"]
)

model.eval()

print("ViT model loaded successfully!")


# ==========================================================
# 4. IMAGE PREPROCESSING (unchanged)
# ==========================================================

preprocess = transforms.Compose([

    transforms.ToPILImage(),

    transforms.Resize(
        (IMG_SIZE, IMG_SIZE)
    ),

    transforms.ToTensor(),

    transforms.Normalize(
        mean=mean,
        std=std
    )
])


# ==========================================================
# 5. SHARED DATA
# ==========================================================
# One Condition is used as the lock for all camera/AI data.
# Threads that need a NEW frame sleep on it instead of spinning.

cond = threading.Condition()

latest_frame = None      # newest raw camera frame (never edited in place)
frame_id = 0             # increases with every new camera frame

latest_jpeg = None       # newest frame WITH the AI overlay, already encoded
jpeg_id = 0              # increases with every new encoded frame

latest_result = {
    "disease": "Waiting for camera",
    "confidence": 0.0,
    "top_predictions": [],
    "inference_ms": 0.0,
    "camera_fps": 0.0,
    "prediction_fps": 0.0,
    "camera_connected": False,
    "status": "STARTING"
}

running = True


# ==========================================================
# 6. CAMERA CAPTURE THREAD
# ==========================================================

def camera_worker():

    global latest_frame, frame_id

    cap = None

    frame_counter = 0
    fps_update_time = time.time()

    while running:

        if cap is None or not cap.isOpened():

            print("Connecting to ESP32 camera...")

            if cap is not None:
                cap.release()

            cap = cv2.VideoCapture(STREAM_URL)

            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            if not cap.isOpened():

                with cond:
                    latest_result["camera_connected"] = False
                    latest_result["status"] = "CAMERA DISCONNECTED"

                time.sleep(2)
                continue

            print("ESP32 camera connected!")

        ret, frame = cap.read()

        if not ret or frame is None:

            cap.release()
            cap = None

            with cond:
                latest_result["camera_connected"] = False
                latest_result["status"] = "RECONNECTING"

            time.sleep(0.2)
            continue

        now = time.time()

        frame_counter += 1

        with cond:

            if now - fps_update_time >= 1.0:

                latest_result["camera_fps"] = round(
                    frame_counter / (now - fps_update_time), 1
                )

                frame_counter = 0
                fps_update_time = now

            latest_frame = frame
            frame_id += 1

            latest_result["camera_connected"] = True

            if latest_result["status"] in (
                "STARTING",
                "CAMERA DISCONNECTED",
                "RECONNECTING"
            ):
                latest_result["status"] = "CAMERA CONNECTED"

            cond.notify_all()

    if cap is not None:
        cap.release()


# ==========================================================
# 7. AI INFERENCE THREAD
# ==========================================================

def inference_worker():

    last_prediction = 0

    while running:

        now = time.time()

        if now - last_prediction < PREDICTION_INTERVAL:

            time.sleep(0.01)
            continue

        with cond:
            frame = latest_frame

        if frame is None:

            time.sleep(0.1)
            continue

        try:

            start = time.perf_counter()

            # OpenCV BGR -> RGB
            rgb = cv2.cvtColor(
                frame,
                cv2.COLOR_BGR2RGB
            )

            # Resize before tensor creation
            rgb = cv2.resize(
                rgb,
                (IMG_SIZE, IMG_SIZE),
                interpolation=cv2.INTER_AREA
            )

            tensor = preprocess(
                rgb
            ).unsqueeze(0).to(DEVICE)

            with torch.inference_mode():

                output = model(tensor)

                probabilities = torch.softmax(
                    output,
                    dim=1
                )[0]

            confidence, predicted = torch.max(
                probabilities,
                dim=0
            )

            inference_ms = (
                time.perf_counter() - start
            ) * 1000

            disease = CLASS_NAMES[predicted.item()]

            confidence_value = confidence.item() * 100

            top_values, top_indices = torch.topk(
                probabilities,
                min(3, len(CLASS_NAMES))
            )

            top_predictions = []

            for value, index in zip(
                top_values.tolist(),
                top_indices.tolist()
            ):

                top_predictions.append({
                    "name": CLASS_NAMES[index],
                    "confidence": round(value * 100, 2)
                })

            elapsed = max(
                time.time() - last_prediction,
                0.001
            )

            prediction_fps = 1.0 / elapsed

            last_prediction = time.time()

            with cond:

                latest_result.update({
                    "disease": disease,
                    "confidence": round(confidence_value, 2),
                    "top_predictions": top_predictions,
                    "inference_ms": round(inference_ms, 1),
                    "prediction_fps": round(prediction_fps, 2),
                    "status": "AI RUNNING"
                })

        except Exception as e:

            print("AI error:", e)

            with cond:
                latest_result["status"] = "AI ERROR"

            time.sleep(0.5)


# ==========================================================
# 8. VIDEO ENCODER THREAD
# ==========================================================
# Draws the AI overlay and encodes the JPEG ONCE per camera frame.
# Every phone/laptop then receives the same ready-made bytes, so
# adding viewers costs almost no extra CPU.

def encoder_worker():

    global latest_jpeg, jpeg_id

    last_id = 0

    while running:

        with cond:

            cond.wait_for(
                lambda: frame_id != last_id or not running,
                timeout=1.0
            )

            if frame_id == last_id:
                continue

            frame = latest_frame
            last_id = frame_id
            result = dict(latest_result)

        if frame is None:
            continue

        image = frame.copy()

        height, width = image.shape[:2]

        cv2.rectangle(
            image,
            (0, 0),
            (width, min(95, height)),
            (20, 45, 30),
            -1
        )

        cv2.putText(
            image,
            "RICE DISEASE AI",
            (10, 27),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 0),
            2
        )

        cv2.putText(
            image,
            f"{result['disease']} | {result['confidence']:.1f}%",
            (10, 63),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            2
        )

        ok, buffer = cv2.imencode(
            ".jpg",
            image,
            [cv2.IMWRITE_JPEG_QUALITY, 75]
        )

        if not ok:
            continue

        with cond:
            latest_jpeg = buffer.tobytes()
            jpeg_id += 1
            cond.notify_all()


# ==========================================================
# 9. ROVER LINK
# ==========================================================
# The browser never talks to the rover directly. It talks to this
# app, and this app talks to the rover. That keeps one login, one
# address, and no cross-origin problems.

rover_lock = threading.Lock()
rover_state = None          # last good JSON from the rover
rover_ok_at = 0.0           # time of the last good reply
rover_busy_until = 0.0      # rover is blocked while measuring


def poll_rover_once():

    global rover_state, rover_ok_at

    try:

        reply = requests.get(
            f"{ROVER_BASE}/api/status",
            auth=ROVER_AUTH,
            timeout=(0.8, 1.5)
        )

        reply.raise_for_status()

        data = reply.json()

    except (requests.RequestException, ValueError):
        return False

    with rover_lock:
        rover_state = data
        rover_ok_at = time.time()

    return True


def rover_worker():

    while running:

        if time.time() >= rover_busy_until:
            poll_rover_once()

        time.sleep(ROVER_POLL_INTERVAL)


# What the browser may ask the rover to do:
#   action -> (rover path, allowed parameters, read timeout in seconds)
ROVER_ACTIONS = {
    "drive":     ("/api/drive",     {"d"}, 1.0),
    "mode":      ("/api/mode",      {"m"}, 2.0),
    "pump":      ("/api/pump",      {"on", "sec"}, 2.0),
    "seed":      ("/api/seed",      {"n"}, 2.0),
    "measure":   ("/api/measure",   set(), 8.0),
    "sensorraw": ("/api/sensorraw", set(), 3.0),
    "servotest": ("/api/servotest", {"a"}, 2.0),
    "settings":  ("/api/settings", {
        "seedEn", "seedMode", "seedEvery", "seedCnt", "seedH", "seedM",
        "pumpEn", "pumpEvery", "pumpSec"
    }, 3.0),
}


# ==========================================================
# 10. LOGIN
# ==========================================================

def _same(a, b):
    return hmac.compare_digest(
        (a or "").encode("utf-8"),
        (b or "").encode("utf-8")
    )


@app.before_request
def require_login():

    if not AUTH_ENABLED:
        return None

    auth = request.authorization

    if auth and _same(auth.username, DASH_USER) \
            and _same(auth.password, DASH_PASS):
        return None

    return Response(
        "Login required",
        401,
        {"WWW-Authenticate": 'Basic realm="Rice Rover"'}
    )


# ==========================================================
# 11. THE DASHBOARD PAGE
# ==========================================================

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rice Rover</title>
<style>
:root{
  --paper:#EAF0EB;
  --surface:#FFFFFF;
  --ink:#15231B;
  --muted:#58695F;
  --line:#C9D5CC;
  --paddy:#1D6B43;
  --paddy-deep:#0F3F27;
  --paddy-tint:#DDEEE3;
  --water:#25678F;
  --warn:#9A5E08;
  --bad:#AE2F27;
  --ok:#1B8449;
  --screen:#0C130F;
  --font:"Avenir Next","Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
}
*{box-sizing:border-box;margin:0;padding:0;-webkit-tap-highlight-color:transparent}
body{
  background:var(--paper);color:var(--ink);
  font-family:var(--font);font-size:15px;line-height:1.45;
  font-variant-numeric:tabular-nums;
}
button,input,select{font:inherit;color:inherit}
:focus-visible{outline:3px solid var(--water);outline-offset:2px}

/* ---------- top bar ---------- */
.top{
  display:flex;flex-wrap:wrap;gap:8px 24px;align-items:center;justify-content:space-between;
  max-width:1280px;margin:0 auto;padding:14px 20px 4px;
}
.top h1{font-size:22px;font-weight:700;color:var(--paddy-deep);letter-spacing:-.01em}
.top p{color:var(--muted);font-size:13px}
.health{display:flex;flex-wrap:wrap;gap:6px 18px;list-style:none}
.health li{display:flex;align-items:center;gap:7px;font-size:13px;font-weight:600}
.dot{width:10px;height:10px;border-radius:50%;background:var(--muted);flex:none}
.dot.ok{background:var(--ok)}
.dot.warn{background:var(--warn)}
.dot.bad{background:var(--bad)}

/* ---------- layout ---------- */
.layout{
  display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:28px;
  max-width:1280px;margin:0 auto;padding:12px 20px 48px;
}
.stage{
  position:sticky;top:12px;align-self:start;
  max-height:calc(100vh - 24px);overflow-y:auto;
}
.viewport{
  background:var(--screen);border-radius:12px;overflow:hidden;
  aspect-ratio:4/3;max-height:56vh;width:100%;
}
.viewport img{width:100%;height:100%;object-fit:contain;display:block}

/* ---------- AI verdict (the memorable part) ---------- */
.verdict{padding:16px 2px 6px}
.verdict .label{color:var(--muted);font-size:13px}
.verdict .name{
  font-size:clamp(26px,4.2vw,38px);font-weight:800;line-height:1.1;
  color:var(--paddy-deep);margin:2px 0 10px;overflow-wrap:anywhere;
  letter-spacing:-.015em;
}
.gauge{display:flex;align-items:center;gap:12px}
.gauge .track{flex:1;height:12px;background:var(--paddy-tint);border-radius:99px;overflow:hidden}
.gauge .fill{height:100%;width:0;background:var(--paddy);border-radius:99px;transition:width .35s}
.gauge .pct{font-size:22px;font-weight:700;min-width:4.5ch;text-align:right}
.rank{list-style:none;margin-top:12px;border-top:1px solid var(--line)}
.rank li{display:flex;justify-content:space-between;gap:10px;padding:8px 0;border-bottom:1px solid var(--line);font-size:14px}
.rank li:first-child{font-weight:700}
.rank .empty{color:var(--muted);font-weight:400}

/* ---------- control panels ---------- */
.panels{display:flex;flex-direction:column;gap:6px;min-width:0}
.banner{
  display:none;background:#F8E4E1;border:1px solid #E3B2AC;color:#7C211B;
  border-radius:10px;padding:10px 12px;font-size:14px;margin-bottom:6px;
}
body.rover-off .banner{display:block}
section.block{padding:16px 0 18px;border-top:1px solid var(--line)}
section.block:first-of-type{border-top:0;padding-top:4px}
.block h2{font-size:17px;font-weight:700;margin-bottom:10px}
.hint{color:var(--muted);font-size:13px;margin-top:6px}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.row>*{flex:1 1 0;min-width:0}
.field{display:block;margin-top:10px;font-size:13px;color:var(--muted)}
.field input[type=number],.field select{
  display:block;width:100%;margin-top:4px;padding:9px 10px;border-radius:8px;
  border:1px solid #A9B9AE;background:var(--surface);color:var(--ink);
}
.check{display:flex;align-items:center;gap:8px;margin-top:12px;font-size:14px;color:var(--ink)}
.check input{width:18px;height:18px;accent-color:var(--paddy)}
input[type=range]{width:100%;margin:8px 0;accent-color:var(--paddy)}

.btn{
  background:var(--paddy);color:#fff;border:0;border-radius:10px;
  padding:11px 14px;font-weight:700;cursor:pointer;min-height:44px;
}
.btn:active{background:var(--paddy-deep)}
.btn.quiet{background:var(--surface);color:var(--paddy-deep);border:1.5px solid var(--paddy)}
.btn.quiet:active{background:var(--paddy-tint)}
.btn.stop{background:var(--bad)}
.btn.water{background:var(--water)}
.btn[disabled]{opacity:.45;cursor:not-allowed}
.btn.wide{width:100%}

.seg{display:flex;border:1.5px solid var(--paddy);border-radius:10px;overflow:hidden}
.seg button{flex:1;background:var(--surface);border:0;padding:10px;font-weight:700;color:var(--paddy-deep);cursor:pointer;min-height:44px}
.seg button[aria-pressed=true]{background:var(--paddy);color:#fff}

/* driving pad */
.pad{
  display:grid;grid-template-columns:repeat(3,1fr);gap:8px;
  max-width:300px;margin:14px auto 6px;
}
.pad button{
  min-height:58px;touch-action:none;-webkit-user-select:none;user-select:none;
  -webkit-touch-callout:none;
}
.pad button.active{background:var(--paddy-deep)}
.readouts{display:flex;flex-wrap:wrap;gap:6px 22px;margin-top:10px;font-size:14px}
.readouts b{font-weight:700}

/* sensors */
.sensors{display:grid;grid-template-columns:1fr 1fr;gap:10px 18px;margin-bottom:12px}
.sensors div{border-left:3px solid var(--paddy);padding-left:10px}
.sensors dt{color:var(--muted);font-size:13px}
.sensors dd{font-size:24px;font-weight:700}

/* system list */
.sys{display:grid;grid-template-columns:1fr 1fr;gap:10px 18px}
.sys dt{color:var(--muted);font-size:13px}
.sys dd{font-size:18px;font-weight:700}

footer{max-width:1280px;margin:0 auto;padding:0 20px 30px;color:var(--muted);font-size:12px}

/* ---------- phone ---------- */
@media(max-width:860px){
  .layout{grid-template-columns:1fr;gap:0;padding:0 12px 40px}
  .top{padding:12px 12px 4px}
  .stage{display:contents}
  .viewport{
    position:sticky;top:0;z-index:20;max-height:32vh;border-radius:0 0 12px 12px;
    margin:0 -12px;width:calc(100% + 24px);
  }
  .panels{padding-top:6px}
}
@media(prefers-reduced-motion:reduce){.gauge .fill{transition:none}}
</style>
</head>
<body>

<header class="top">
  <div>
    <h1>Rice Rover</h1>
    <p>Live camera, rice disease AI and rover control</p>
  </div>
  <ul class="health" aria-label="System status">
    <li><span class="dot" id="dotCam"></span><span id="txtCam">Camera</span></li>
    <li><span class="dot" id="dotRover"></span><span id="txtRover">Rover</span></li>
    <li><span class="dot" id="dotAi"></span><span id="txtAi">AI</span></li>
  </ul>
</header>

<main class="layout">

  <div class="stage">
    <div class="viewport">
      <img src="/video_feed" alt="Live camera with AI result">
    </div>

    <div class="verdict" aria-live="polite">
      <div class="label">Detected on the camera now</div>
      <div class="name" id="disease">Waiting for camera</div>
      <div class="gauge">
        <div class="track"><div class="fill" id="bar"></div></div>
        <div class="pct" id="confidence">0%</div>
      </div>
      <ul class="rank" id="topPredictions"><li class="empty">Waiting for the AI</li></ul>
    </div>
  </div>

  <div class="panels">

    <div class="banner" role="alert">
      The rover is not responding. Check that it is powered on and on the same Wi-Fi. Controls work again as soon as it reconnects.
    </div>

    <section class="block">
      <h2>Drive</h2>
      <div class="seg" role="group" aria-label="Driving mode">
        <button id="modeManual" aria-pressed="true" onclick="setMode('manual')">Manual</button>
        <button id="modeAuto" aria-pressed="false" onclick="setMode('auto')">Auto avoid obstacles</button>
      </div>
      <div class="pad" id="pad">
        <div></div><button class="btn" data-dir="f">Forward</button><div></div>
        <button class="btn" data-dir="l">Left</button>
        <button class="btn stop" data-dir="s">Stop</button>
        <button class="btn" data-dir="r">Right</button>
        <div></div><button class="btn" data-dir="b">Back</button><div></div>
      </div>
      <p class="hint" style="text-align:center">Hold a button to drive. On a keyboard, use the arrow keys or W A S D, and space to stop. The rover stops by itself when you let go.</p>
      <div class="readouts">
        <span>Mode: <b id="mode">-</b></span>
        <span>Obstacle distance: <b id="dist">-</b></span>
      </div>
    </section>

    <section class="block">
      <h2>Field sensors</h2>
      <dl class="sensors">
        <div><dt>Temperature</dt><dd id="temp">-</dd></div>
        <div><dt>Humidity</dt><dd id="hum">-</dd></div>
        <div><dt>Water level</dt><dd id="water">-</dd></div>
        <div><dt>Soil moisture</dt><dd id="soil">-</dd></div>
      </dl>
      <button class="btn quiet wide" id="measureBtn" onclick="measure()">Lower arm and measure water and soil</button>
      <p class="hint" id="measureMsg">Water and soil are only read when you press this button.</p>
      <button class="btn quiet wide" style="margin-top:8px" onclick="readRaw()">Read sensors now (arm stays up)</button>
      <p class="hint" id="rawMsg">For calibration: note the raw numbers with the sensor in air, then in water or wet soil.</p>
    </section>

    <section class="block">
      <h2>Water pump</h2>
      <div class="row">
        <button class="btn water" onclick="pump(1)">Pump on</button>
        <button class="btn stop" onclick="pump(0)">Pump off</button>
      </div>
      <p class="hint" id="pumpState">Pump: -</p>
      <label class="field">Run once for (seconds)
        <span class="row" style="margin-top:4px">
          <input id="pumpSec" type="number" value="10" min="1" max="600" style="margin:0;padding:9px 10px;border:1px solid #A9B9AE;border-radius:8px;background:#fff">
          <button class="btn quiet" onclick="pumpTimed()">Run</button>
        </span>
      </label>
      <label class="check"><input type="checkbox" id="pumpAuto"> Water automatically on a schedule</label>
      <label class="field">Water every (minutes)<input id="pumpEvery" type="number" value="120" min="1" max="1440"></label>
      <label class="field">Water for (seconds)<input id="pumpRun" type="number" value="10" min="1" max="600"></label>
    </section>

    <section class="block">
      <h2>Seed dropper</h2>
      <label class="field" for="angle">Gate angle: <b id="angleVal">0</b> degrees</label>
      <input id="angle" type="range" min="0" max="180" value="0"
             oninput="$('angleVal').textContent=this.value" onchange="setAngle(this.value)">
      <div class="row">
        <button class="btn quiet" onclick="setAngle(0)">Close gate</button>
        <button class="btn quiet" onclick="setAngle(90)">Open gate</button>
      </div>

      <label class="field">Drop seeds now (count)
        <span class="row" style="margin-top:4px">
          <input id="dropNow" type="number" min="1" max="20" value="1" style="margin:0;padding:9px 10px;border:1px solid #A9B9AE;border-radius:8px;background:#fff">
          <button class="btn" onclick="dropSeeds()">Drop</button>
        </span>
      </label>
      <p class="hint" id="seedState">Seeds waiting: -</p>

      <label class="check"><input type="checkbox" id="seedAuto"> Drop seeds automatically on a schedule</label>
      <label class="field">Schedule type
        <select id="seedMode">
          <option value="0">Every few minutes</option>
          <option value="1">Once a day at a set time</option>
        </select>
      </label>
      <label class="field">Every (minutes)<input id="seedEvery" type="number" value="60" min="1" max="1440"></label>
      <div class="row">
        <label class="field">Hour<input id="seedH" type="number" min="0" max="23" value="7"></label>
        <label class="field">Minute<input id="seedM" type="number" min="0" max="59" value="0"></label>
      </div>
      <label class="field">Seeds per scheduled drop<input id="seedCnt" type="number" min="1" max="20" value="1"></label>

      <button class="btn wide" style="margin-top:14px" onclick="saveSettings()">Save pump and seed schedules</button>
      <p class="hint" id="settingsMsg"></p>
    </section>

    <section class="block">
      <h2>System</h2>
      <dl class="sys">
        <div><dt>Camera speed</dt><dd id="cameraFps">0 fps</dd></div>
        <div><dt>AI speed</dt><dd id="aiFps">0 per second</dd></div>
        <div><dt>AI time per image</dt><dd id="inference">0 ms</dd></div>
        <div><dt>AI runs on</dt><dd id="device">-</dd></div>
      </dl>
      <div class="row" style="margin-top:12px">
        <button class="btn quiet" onclick="flipCam('v')">Flip camera upside down</button>
        <button class="btn quiet" onclick="flipCam('h')">Mirror camera</button>
      </div>
    </section>

  </div>
</main>

<footer>ESP32-S3 camera, OpenCV, PyTorch ViT and the rover controller, shown on one page.</footer>

<script>
const $ = id => document.getElementById(id);

function post(path, params) {
  const q = params ? '?' + new URLSearchParams(params).toString() : '';
  return fetch(path + q, {method: 'POST', credentials: 'same-origin'});
}
function rover(action, params) { return post('/api/rover/' + action, params); }

let modeNow = 'manual', settingsLoaded = false;
let holdTimer = null, holdDir = null;

/* ---------------- driving ---------------- */
function sendDrive(d) {
  if (modeNow === 'auto' && d !== 's') return;
  rover('drive', {d}).catch(() => {});
}
function stopHold() {
  if (holdTimer) { clearInterval(holdTimer); holdTimer = null; }
  holdDir = null;
  document.querySelectorAll('#pad button.active').forEach(b => b.classList.remove('active'));
}
function stopDrive() { stopHold(); sendDrive('s'); }
function startDrive(d) {
  if (d === 's') { stopDrive(); return; }
  if (modeNow === 'auto') return;
  stopHold();
  holdDir = d;
  const btn = document.querySelector('#pad [data-dir="' + d + '"]');
  if (btn) btn.classList.add('active');
  sendDrive(d);
  holdTimer = setInterval(() => sendDrive(d), 150);
}

document.querySelectorAll('#pad [data-dir]').forEach(b => {
  const d = b.dataset.dir;
  b.addEventListener('pointerdown', e => { e.preventDefault(); startDrive(d); });
  ['pointerup', 'pointercancel', 'pointerleave'].forEach(ev =>
    b.addEventListener(ev, () => { if (d !== 's' && holdDir === d) stopDrive(); }));
  b.addEventListener('contextmenu', e => e.preventDefault());
});

const KEYS = {arrowup:'f', w:'f', arrowdown:'b', s:'b', arrowleft:'l', a:'l', arrowright:'r', d:'r'};
function typing(e) { return /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName); }
window.addEventListener('keydown', e => {
  if (typing(e)) return;
  const k = e.key.toLowerCase();
  if (k === ' ') { e.preventDefault(); stopDrive(); return; }
  if (KEYS[k]) { e.preventDefault(); if (!e.repeat) startDrive(KEYS[k]); }
});
window.addEventListener('keyup', e => {
  const k = e.key.toLowerCase();
  if (KEYS[k] && KEYS[k] === holdDir) stopDrive();
});
window.addEventListener('blur', stopDrive);
document.addEventListener('visibilitychange', () => { if (document.hidden) stopDrive(); });

function showMode(m) {
  modeNow = m;
  $('modeManual').setAttribute('aria-pressed', m === 'manual');
  $('modeAuto').setAttribute('aria-pressed', m === 'auto');
  $('mode').textContent = m === 'auto' ? 'Auto avoid obstacles' : 'Manual';
  document.querySelectorAll('#pad button').forEach(b => {
    b.disabled = (m === 'auto' && b.dataset.dir !== 's');
  });
}
async function setMode(m) {
  stopHold();
  try { await rover('mode', {m}); showMode(m); } catch (e) {}
}

/* ---------------- rover actions ---------------- */
async function pump(on) { await rover('pump', {on}).catch(() => {}); }
async function pumpTimed() {
  const sec = Math.max(1, Math.min(600, Number($('pumpSec').value) || 10));
  await rover('pump', {sec}).catch(() => {});
}
async function setAngle(a) {
  a = Math.max(0, Math.min(180, Number(a) || 0));
  $('angle').value = a; $('angleVal').textContent = a;
  await rover('servotest', {a}).catch(() => {});
}
async function dropSeeds() {
  const n = Math.max(1, Math.min(20, Number($('dropNow').value) || 1));
  await rover('seed', {n}).catch(() => {});
}
async function measure() {
  const btn = $('measureBtn');
  btn.disabled = true;
  $('measureMsg').textContent = 'The rover has stopped and is lowering its arm. This takes a few seconds.';
  try {
    const r = await rover('measure');
    $('measureMsg').textContent = r.ok ? 'Measurement complete.' : 'The rover did not answer. Try again.';
  } catch (e) {
    $('measureMsg').textContent = 'The rover did not answer. Try again.';
  }
  btn.disabled = false;
  refresh();
}
async function readRaw() {
  $('rawMsg').textContent = 'Reading...';
  try {
    const r = await rover('sensorraw');
    if (!r.ok) throw new Error('bad reply');
    const d = await r.json();
    $('rawMsg').textContent = 'Raw readings (0 to 4095): water ' + d.water + ', soil ' + d.soil;
  } catch (e) {
    $('rawMsg').textContent = 'The rover did not answer. Try again.';
  }
}
async function saveSettings() {
  try {
    const r = await rover('settings', {
      seedEn: $('seedAuto').checked ? '1' : '0',
      seedMode: $('seedMode').value,
      seedEvery: $('seedEvery').value,
      seedCnt: $('seedCnt').value,
      seedH: $('seedH').value,
      seedM: $('seedM').value,
      pumpEn: $('pumpAuto').checked ? '1' : '0',
      pumpEvery: $('pumpEvery').value,
      pumpSec: $('pumpRun').value
    });
    $('settingsMsg').textContent = r.ok ? 'Schedules saved on the rover.' : 'The rover did not accept the schedules. Try again.';
  } catch (e) {
    $('settingsMsg').textContent = 'The rover did not accept the schedules. Try again.';
  }
}
async function flipCam(dir) {
  try { await post('/api/flip/' + dir); } catch (e) { alert('The camera flip request failed.'); }
}

/* Fill the schedule boxes once, from the rover. Never overwrite them while someone is editing. */
function fillSettings(c) {
  $('seedAuto').checked = !!c.seedEn;
  $('seedMode').value = c.seedMode;
  $('seedEvery').value = c.seedEvery;
  $('seedCnt').value = c.seedCnt;
  $('seedH').value = c.seedH;
  $('seedM').value = c.seedM;
  $('pumpAuto').checked = !!c.pumpEn;
  $('pumpEvery').value = c.pumpEvery;
  $('pumpRun').value = c.pumpSec;
}

/* ---------------- status display ---------------- */
function health(dotId, txtId, level, text) {
  $(dotId).className = 'dot ' + level;
  $(txtId).textContent = text;
}
function sentence(s) {
  s = String(s || '').toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function render(d) {
  // camera + AI
  health('dotCam', 'txtCam', d.camera_connected ? 'ok' : 'bad',
         d.camera_connected ? 'Camera live, ' + d.camera_fps + ' fps' : 'Camera offline');
  const aiLevel = d.status === 'AI RUNNING' ? 'ok' : (d.status === 'AI ERROR' ? 'bad' : 'warn');
  health('dotAi', 'txtAi', aiLevel, sentence(d.status));

  $('disease').textContent = d.disease;
  $('confidence').textContent = d.confidence + '%';
  $('bar').style.width = Math.min(100, Math.max(0, d.confidence)) + '%';

  const list = $('topPredictions');
  list.innerHTML = '';
  if (!d.top_predictions.length) {
    const li = document.createElement('li');
    li.className = 'empty'; li.textContent = 'Waiting for the AI';
    list.appendChild(li);
  }
  d.top_predictions.forEach(item => {
    const li = document.createElement('li');
    const name = document.createElement('span'); name.textContent = item.name;
    const score = document.createElement('span'); score.textContent = item.confidence + '%';
    li.appendChild(name); li.appendChild(score);
    list.appendChild(li);
  });

  $('cameraFps').textContent = d.camera_fps + ' fps';
  $('aiFps').textContent = d.prediction_fps + ' per second';
  $('inference').textContent = d.inference_ms + ' ms';
  $('device').textContent = String(d.device).toUpperCase();

  // rover
  document.body.classList.toggle('rover-off', !d.rover_online);
  if (d.rover_measuring) health('dotRover', 'txtRover', 'warn', 'Rover measuring');
  else if (d.rover_online) health('dotRover', 'txtRover', 'ok', 'Rover online');
  else health('dotRover', 'txtRover', 'bad', 'Rover offline');

  const s = d.rover;
  if (s) {
    $('dist').textContent = s.dist == null ? 'No echo' : s.dist + ' cm';
    $('temp').textContent = s.temp == null ? '-' : s.temp + ' \u00B0C';
    $('hum').textContent = s.hum == null ? '-' : s.hum + ' %';
    $('water').textContent = s.water + ' %';
    $('soil').textContent = s.soil + ' %';
    $('pumpState').textContent = 'Pump: ' + (s.pump ? 'on' : 'off');
    $('seedState').textContent = 'Seeds waiting: ' + s.seed;
    showMode(s.mode);
    if (!settingsLoaded && s.cfg) { settingsLoaded = true; fillSettings(s.cfg); }
  }
}

async function refresh() {
  try {
    const r = await fetch('/api/status', {cache: 'no-store', credentials: 'same-origin'});
    if (!r.ok) throw new Error('status ' + r.status);
    render(await r.json());
  } catch (e) {
    health('dotCam', 'txtCam', 'bad', 'Dashboard server not reachable');
  }
}

showMode('manual');
refresh();
setInterval(refresh, 1000);
</script>
</body>
</html>
"""


# ==========================================================
# 12. ROUTES
# ==========================================================

@app.route("/")
def home():

    return Response(HTML, mimetype="text/html")


def generate_video():

    last = 0

    while running:

        with cond:

            cond.wait_for(
                lambda: jpeg_id != last or not running,
                timeout=2.0
            )

            if jpeg_id == last:
                continue

            data = latest_jpeg
            last = jpeg_id

        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n"
            + data
            + b"\r\n"
        )


@app.route("/video_feed")
def video_feed():

    return Response(
        generate_video(),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )


@app.route("/api/status")
def api_status():

    with cond:
        data = dict(latest_result)

    with rover_lock:
        state = rover_state
        age = time.time() - rover_ok_at if rover_ok_at else None

    measuring = time.time() < rover_busy_until

    data["device"] = str(DEVICE)
    data["rover"] = state
    data["rover_measuring"] = measuring
    data["rover_online"] = bool(
        measuring or (age is not None and age < ROVER_STALE_SECONDS)
    )

    return jsonify(data)


@app.route("/api/rover/<action>", methods=["POST"])
def api_rover(action):

    global rover_busy_until

    if action not in ROVER_ACTIONS:
        return jsonify({"success": False, "error": "Unknown action"}), 404

    path, allowed, read_timeout = ROVER_ACTIONS[action]

    params = {
        key: value[:40]
        for key, value in request.args.items()
        if key in allowed
    }

    if action == "drive" and params.get("d") not in ("f", "b", "l", "r", "s"):
        return jsonify({"success": False, "error": "Invalid direction"}), 400

    if action == "mode" and params.get("m") not in ("manual", "auto"):
        return jsonify({"success": False, "error": "Invalid mode"}), 400

    measuring = action == "measure"

    if measuring:
        # The rover cannot answer anything else while its arm moves.
        rover_busy_until = time.time() + read_timeout + 1

    try:

        reply = requests.get(
            f"{ROVER_BASE}{path}",
            params=params,
            auth=ROVER_AUTH,
            timeout=(0.8, read_timeout)
        )

        reply.raise_for_status()

    except requests.RequestException as e:

        return jsonify({"success": False, "error": str(e)}), 502

    finally:

        if measuring:
            rover_busy_until = 0.0

    if action == "sensorraw":
        return Response(reply.text, mimetype="application/json")

    if measuring or action in ("settings", "mode"):
        poll_rover_once()

    return jsonify({"success": True})


@app.route("/api/flip/<direction>", methods=["POST"])
def api_flip(direction):

    if direction not in ("v", "h"):

        return jsonify({
            "success": False,
            "error": "Invalid direction"
        }), 400

    try:

        response = requests.get(
            FLIP_URL,
            params={"dir": direction},
            timeout=2
        )

        response.raise_for_status()

        return jsonify({
            "success": True,
            "message": "Camera flip request sent"
        })

    except requests.RequestException as e:

        return jsonify({
            "success": False,
            "error": str(e)
        }), 502


# ==========================================================
# 13. START APPLICATION
# ==========================================================

if __name__ == "__main__":

    for target in (
        camera_worker,
        inference_worker,
        encoder_worker,
        rover_worker
    ):
        threading.Thread(target=target, daemon=True).start()

    print("\n" + "=" * 55)
    print("RICE ROVER DASHBOARD STARTED")
    print("=" * 55)

    print("Computer: http://127.0.0.1:%d" % PORT)
    print("Mobile:   http://YOUR_COMPUTER_IP:%d" % PORT)
    print("Camera:   ", STREAM_URL)
    print("Rover:    ", ROVER_BASE)

    if AUTH_ENABLED:
        print("Login:    ", DASH_USER, "/ (password set in DASH_PASS)")

    print("\nPress CTRL+C to stop the server.")

    try:

        app.run(
            host=HOST,
            port=PORT,
            debug=False,
            threaded=True,
            use_reloader=False
        )

    finally:

        running = False
        with cond:
            cond.notify_all()
