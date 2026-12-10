
import os
import cv2
import torch
import timm
import numpy as np
import pandas as pd
import torch.nn as nn

from pathlib import Path
from PIL import Image
from torchvision import transforms

# =====================================
# 1. PROJECT CONFIGURATION
# =====================================

BASE_DIR = Path(__file__).resolve().parent

MODEL_PATH = BASE_DIR / "rice_vit_final.pth"
TEST_FOLDER = BASE_DIR / "test_images"
RESULT_FOLDER = BASE_DIR / "results"

RESULT_FOLDER.mkdir(exist_ok=True)

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)

print("=" * 50)
print("RICE LEAF DISEASE DETECTION")
print("=" * 50)

print("Device:", DEVICE)

# =====================================
# 2. LOAD TRAINED CHECKPOINT
# =====================================

if not MODEL_PATH.exists():
    raise FileNotFoundError(f"Model not found: {MODEL_PATH}")

try:
    checkpoint = torch.load(
        MODEL_PATH,
        map_location=DEVICE,
        weights_only=True
    )
except TypeError:
    # For older PyTorch versions
    checkpoint = torch.load(
        MODEL_PATH,
        map_location=DEVICE
    )

CLASS_NAMES = checkpoint["class_names"]
IMG_SIZE = checkpoint["img_size"]

print("\nModel classes:", CLASS_NAMES)
print("Image size:", IMG_SIZE)

# =====================================
# 3. REBUILD ORIGINAL ViT MODEL
# =====================================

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

print("\nSUCCESS: Trained model loaded!")

# =====================================
# 4. IMAGE PREPROCESSING
# =====================================

preprocess = transforms.Compose([

    transforms.Resize((IMG_SIZE, IMG_SIZE)),

    transforms.ToTensor(),

    transforms.Normalize(
        mean=checkpoint["mean"],
        std=checkpoint["std"]
    )
])

# =====================================
# 5. FIND TEST IMAGES
# =====================================

extensions = [".jpg", ".jpeg", ".png", ".bmp"]

image_files = [
    p for p in TEST_FOLDER.rglob("*")
    if p.is_file() and p.suffix.lower() in extensions
]

if not image_files:
    raise ValueError("No test images found!")

print("\nTotal test images:", len(image_files))

# =====================================
# 6. PREDICTION FUNCTION
# =====================================

def predict_image(image_path):

    image = cv2.imread(str(image_path))

    if image is None:
        print("Could not read:", image_path)
        return None

    # OpenCV BGR to RGB
    image = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2RGB
    )

    image = Image.fromarray(image)

    # Apply original preprocessing
    input_tensor = preprocess(image)

    input_tensor = input_tensor.unsqueeze(0).to(DEVICE)

    with torch.inference_mode():

        output = model(input_tensor)

        probabilities = torch.softmax(output, dim=1)

        confidence, predicted = torch.max(
            probabilities,
            dim=1
        )

    predicted_class = CLASS_NAMES[predicted.item()]

    confidence_value = confidence.item() * 100

    return predicted_class, confidence_value

# =====================================
# 7. TEST ALL IMAGES
# =====================================

results = []

print("\nSTARTING TESTING...\n")

for index, image_path in enumerate(image_files, start=1):

    prediction = predict_image(image_path)

    if prediction is None:
        continue

    predicted_class, confidence = prediction

    print("-" * 50)

    print("Image:", image_path.name)

    print("Predicted Disease:", predicted_class)

    print("Confidence:", f"{confidence:.2f}%")

    # Parent folder can act as ground-truth label
    # when images are organized into class folders.
    actual_class = image_path.parent.name

    actual_label = (
        actual_class if actual_class in CLASS_NAMES
        else ""
    )

    results.append({
        "Image": image_path.name,
        "Actual_Class": actual_label,
        "Predicted_Class": predicted_class,
        "Confidence": round(confidence, 2),
        "Correct": (
            predicted_class == actual_label
            if actual_label else None
        )
    })

# =====================================
# 8. SAVE RESULTS
# =====================================

df = pd.DataFrame(results)

csv_path = RESULT_FOLDER / "predictions.csv"

df.to_csv(csv_path, index=False)

print("\n" + "=" * 50)
print("TESTING COMPLETED")
print("=" * 50)

print("Total processed:", len(df))

print("Results saved:", csv_path)

# =====================================
# 9. ACCURACY IF LABELS ARE AVAILABLE
# =====================================

labeled = df[df["Actual_Class"] != ""]

if len(labeled) > 0:

    accuracy = (
        labeled["Correct"].sum() / len(labeled)
    ) * 100

    print(
        f"\nTest Accuracy: {accuracy:.2f}%"
    )

    print("Labeled images:", len(labeled))

else:

    print(
        "\nAccuracy not calculated."
        "\nOrganize images into class folders "
        "to compare predictions with actual labels."
    )
