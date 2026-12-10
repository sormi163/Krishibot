
import time
import cv2
import torch
import timm
import requests
import numpy as np
import torch.nn as nn

from pathlib import Path
from PIL import Image
from torchvision import transforms


# =====================================================
# 1. CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent

MODEL_PATH = BASE_DIR / "rice_vit_final.pth"

ESP32_IP = "192.168.0.83"

STREAM_URL = f"http://{ESP32_IP}/stream"
FLIP_URL = f"http://{ESP32_IP}/flip"

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)

# Run a new prediction every 0.7 seconds
PREDICTION_INTERVAL = 0.7

# Minimum confidence for a prediction to be displayed
CONFIDENCE_THRESHOLD = 50.0

print("=" * 60)
print("LIVE RICE LEAF DISEASE DETECTION")
print("=" * 60)

print("Device:", DEVICE)
print("Camera:", STREAM_URL)


# =====================================================
# 2. LOAD TRAINED MODEL
# =====================================================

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
IMG_SIZE = checkpoint["img_size"]

print("\nAvailable classes:")

for name in CLASS_NAMES:
    print("-", name)


# =====================================================
# 3. BUILD ORIGINAL ViT ARCHITECTURE
# =====================================================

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


model = build_vit(
    num_classes=len(CLASS_NAMES)
).to(DEVICE)

model.load_state_dict(
    checkpoint["model_state_dict"]
)

model.eval()

print("\nSUCCESS: Rice disease model loaded!")


# =====================================================
# 4. IMAGE PREPROCESSING
# =====================================================

preprocess = transforms.Compose([

    transforms.Resize(
        (IMG_SIZE, IMG_SIZE)
    ),

    transforms.ToTensor(),

    transforms.Normalize(
        mean=checkpoint["mean"],
        std=checkpoint["std"]
    )
])


# =====================================================
# 5. PREDICTION FUNCTION
# =====================================================

def predict_disease(frame):

    # OpenCV BGR -> RGB
    rgb_image = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2RGB
    )

    pil_image = Image.fromarray(rgb_image)

    # Apply the SAME preprocessing used during training
    input_tensor = preprocess(
        pil_image
    ).unsqueeze(0).to(DEVICE)

    with torch.inference_mode():

        output = model(input_tensor)

        probabilities = torch.softmax(
            output,
            dim=1
        )

        confidence, predicted = torch.max(
            probabilities,
            dim=1
        )

    class_index = predicted.item()

    disease = CLASS_NAMES[class_index]

    confidence = confidence.item() * 100

    return disease, confidence


# =====================================================
# 6. CAMERA CONNECTION
# =====================================================

print("\nConnecting to ESP32-S3 camera...")

cap = cv2.VideoCapture(STREAM_URL)

if not cap.isOpened():
    raise RuntimeError(
        "Cannot connect to ESP32 camera. "
        "Check ESP32 IP and Wi-Fi connection."
    )

print("Camera connected successfully!")

print("\nCONTROLS:")
print("Q = Quit")
print("V = Vertical flip")
print("H = Horizontal mirror")
print("R = Reconnect camera")


# =====================================================
# 7. LIVE DETECTION VARIABLES
# =====================================================

last_prediction_time = 0

current_disease = "Waiting for prediction..."
current_confidence = 0.0

fps = 0
previous_time = time.time()

frame_count = 0

# Save a recent prediction for the overlay
prediction_status = "WAITING"


# =====================================================
# 8. MAIN LIVE CAMERA LOOP
# =====================================================

try:

    while True:

        ret, frame = cap.read()

        if not ret or frame is None:

            print("Waiting for camera frame...")

            time.sleep(0.05)

            continue

        now = time.time()

        frame_count += 1

        # Calculate display FPS
        elapsed = now - previous_time

        if elapsed > 0:
            fps = 1.0 / elapsed

        previous_time = now

        # =============================================
        # RUN AI PREDICTION PERIODICALLY
        # =============================================

        if (
            now - last_prediction_time
            >= PREDICTION_INTERVAL
        ):

            try:

                disease, confidence = predict_disease(
                    frame
                )

                current_disease = disease
                current_confidence = confidence

                if confidence >= CONFIDENCE_THRESHOLD:
                    prediction_status = "PREDICTION"
                else:
                    prediction_status = "LOW CONFIDENCE"

                last_prediction_time = now

                print(
                    f"Prediction: {disease} | "
                    f"Confidence: {confidence:.2f}%"
                )

            except Exception as e:

                print("Prediction error:", e)

                prediction_status = "ERROR"

        # =============================================
        # DRAW CAMERA INFORMATION
        # =============================================

        display = frame.copy()

        height, width = display.shape[:2]

        # Top information panel
        cv2.rectangle(
            display,
            (0, 0),
            (width, 50),
            (25, 25, 25),
            -1
        )

        cv2.putText(
            display,
            f"ESP32-S3 CAMERA | FPS: {fps:.1f}",
            (10, 32),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 0),
            2
        )

        # Prediction panel
        panel_height = 125

        cv2.rectangle(
            display,
            (0, height - panel_height),
            (width, height),
            (25, 25, 25),
            -1
        )

        # Disease name
        cv2.putText(
            display,
            f"DISEASE: {current_disease}",
            (10, height - 85),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 255),
            2
        )

        # Confidence
        cv2.putText(
            display,
            f"CONFIDENCE: {current_confidence:.2f}%",
            (10, height - 52),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 0),
            2
        )

        # Status
        cv2.putText(
            display,
            f"STATUS: {prediction_status}",
            (10, height - 18),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            1
        )

        cv2.imshow(
            "ESP32-S3 | LIVE RICE DISEASE DETECTION",
            display
        )

        # =============================================
        # KEYBOARD CONTROLS
        # =============================================

        key = cv2.waitKey(1) & 0xFF

        if key == ord("q"):

            print("Stopping camera...")
            break

        elif key == ord("v"):

            try:

                requests.get(
                    FLIP_URL,
                    params={"dir": "v"},
                    timeout=1.5
                )

                print("Vertical flip requested")

            except requests.exceptions.RequestException as e:

                print("Flip error:", e)

        elif key == ord("h"):

            try:

                requests.get(
                    FLIP_URL,
                    params={"dir": "h"},
                    timeout=1.5
                )

                print("Horizontal mirror requested")

            except requests.exceptions.RequestException as e:

                print("Mirror error:", e)

        elif key == ord("r"):

            print("Reconnecting camera...")

            cap.release()

            time.sleep(1)

            cap = cv2.VideoCapture(STREAM_URL)

            if cap.isOpened():
                print("Camera reconnected!")
            else:
                print("Reconnection failed!")


# =====================================================
# 9. CLEANUP
# =====================================================

except KeyboardInterrupt:

    print("\nStopped by user.")

finally:

    cap.release()

    cv2.destroyAllWindows()

    print("Camera released.")
    print("Live detection stopped.")
