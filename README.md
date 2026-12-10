# KrishiBot

**An AI-Integrated Farming Robot for Smart Irrigation and Rice Leaf Disease Monitoring**

KrishiBot is a low-cost farming robot that irrigates, sows seeds, monitors field conditions and detects rice leaf diseases live from its own camera. The whole system runs on a local Wi-Fi network and is controlled from a phone browser, with no internet connection required.

This repository contains the source code, training notebooks, hardware documents and demo video of our BSc thesis at the Department of Computer Science and Engineering, University of Asia Pacific (UAP).

<p align="center">
  <img src="prototype_front.jpg" alt="KrishiBot prototype" width="320">
</p>

---

## Team

| Name | ID | Main responsibilities |
|---|---|---|
| Afsana Jaman Disha | 22201112 | ESP32 firmware, web dashboard and system integration |
| Rahima Kamal Rahi | 22201114 | Hardware design and wiring, power system, sensor calibration and testing, farmer survey |
| Ayesha Alom Sormi | 22201163 | Dataset preparation, model training and benchmarking, ViT-B/16 deployment with Gradio |

**Supervisor:** Dr. Nazmun Nahid
**Co-supervisor:** Nuzhat Tabassum Progga

---

## Key features

- **Remote driving** from a phone, with automatic stop when the button is released or Wi-Fi is lost
- **Obstacle avoidance** using an HC-SR04 ultrasonic sensor (stops and turns below 25 cm)
- **Field sensing:** temperature and humidity (DHT22), plus soil moisture and water level measured by a servo arm
- **Irrigation:** water pump with manual, timed and scheduled operation
- **Seeding:** servo-driven seed dispenser with on-demand, interval and daily schedules
- **Live rice disease detection** with a fine-tuned ViT-B/16 model on the robot's camera stream
- **Offline, password-protected dashboard** that works in any phone or laptop browser
- **Photo-diagnosis app** (Gradio) with English and Bangla results

---

## System architecture

<p align="center">
  <img src="system_architecture.png" alt="System architecture" width="800">
</p>

| Component | Role |
|---|---|
| Rover ESP32 | Drives the motors and controls the sensors, pump, seed gate and sensor arm |
| ESP32-S3 camera (OV3660) | Streams live MJPEG video on port 81 |
| Laptop server (Flask) | Runs ViT-B/16 on the video and forwards commands to the rover |
| Phone or laptop browser | Shows the dashboard: live video, AI result and all controls |

All devices are connected to **one local Wi-Fi network**. The AI only displays the diagnosis; it does not control the robot, so the final decision stays with the farmer.

---

## Results

The models were trained and evaluated on the same stratified 70/15/15 split (377 test images).

| Model | Accuracy | Macro F1 | Macro AUC |
|---|---|---|---|
| **ViT-B/16** | **90.98%** | **0.8835** | **0.9870** |
| ResNet50 | 88.33% | 0.8518 | 0.9804 |
| EfficientNetV2-S | 88.33% | 0.8592 | 0.9816 |
| DenseNet121 | 87.80% | 0.8417 | 0.9814 |
| SE-ResNeXt50 | 87.27% | 0.8544 | 0.9829 |
| Ensemble (ViT + EfficientNetV2-S) | 89.92% | 0.8693 | — |
| Ensemble (ViT + EfficientNetV2-S + SE-ResNeXt50) | 89.66% | 0.8647 | — |

ViT-B/16 was deployed. On the laptop CPU it takes about 330 ms per image, and the live video runs at 15–26 fps. All ten functional tests (T1–T10) passed. Details are in [`test_results.md`](test_results.md).

---

## Dataset

We used the public **Rice Leaf and Crop Disease Detection Dataset** (Labib, Mim and Mojumdar, Daffodil International University), Mendeley Data, V1, 2024, CC BY 4.0.

- Link: https://data.mendeley.com/datasets/g7tcwvshff/1
- DOI: [10.17632/g7tcwvshff.1](https://doi.org/10.17632/g7tcwvshff.1)
- Only the **2,508 original images** were used (no augmented copies), in five classes: Bacterial Leaf Blight, Rice Blast, Tungro, Healthy Leaf and Rice (panicle).

The dataset is not included in this repository. Please download it from the link above.

---

## Repository contents

| Path | Description |
|---|---|
| `Rover.ino`, `dashboard.h` | Rover ESP32 firmware and on-board dashboard |
| `ESP32_S3_Work.ino` | ESP32-S3 camera firmware (MJPEG stream and flip control) |
| `web_app.py` | Laptop server: camera, AI, video encoder and rover-link threads, plus the main dashboard |
| `live_camera.py` | Live camera and model test with OpenCV |
| `test_model.py` | Batch prediction on a folder of images, with CSV output and accuracy |
| `resnet50.ipynb`, `densenet121.ipynb`, `efficientnetv2-s.ipynb`, `se-resnext50.ipynb`, `vit-b-16.ipynb` | Model training notebooks (Kaggle, Tesla T4) |
| `ensemble-vit-effnet.ipynb`, `ensemble-vit-effnet-seresnext.ipynb` | Soft-voting ensemble notebooks |
| `gradio_live.ipynb` | Photo-diagnosis app (English and Bangla) |
| `requirements.txt` | Python libraries for the server and test tools |
| `system_architecture.png`, `circuit_diagram.png`, `operational_workflow.png` | System diagrams |
| `prototype_front.jpg`, `prototype_closeup.jpg`, `prototype_inside.jpg` | Photos of the prototype |
| `BOM_and_cost.md` | Bill of materials, cost (BDT 7,320) and pin connections |
| `sensor_calibration.md`, `test_results.md`, `survey_summary.md` | Sensor calibration, functional test results and survey summary |
| `dashboard_screenshot.png` | Screenshot of the web dashboard |
| `krishibot_demo_video.mp4` | Demonstration video of the prototype |

---

## Hardware

<p align="center">
  <img src="circuit_diagram.png" alt="Circuit diagram" width="800">
</p>

The complete prototype costs **BDT 7,320** (rover parts BDT 5,920, ESP32-S3 camera board BDT 1,200, PVC body BDT 200). The full component list and pin connections are in [`BOM_and_cost.md`](BOM_and_cost.md).

---

## How to run

### 1. Trained model

The trained checkpoint `rice_vit_final.pth` (about 329 MB) is larger than GitHub's file limit, so it is provided on the [Releases](https://github.com/sormi163/Krishibot/releases) page. Download it and place it in the same folder as `web_app.py`.

### 2. Firmware (Arduino IDE)

1. Install the libraries **ESP32Servo**, **DHT sensor library** and **Adafruit Unified Sensor**.
2. Put `Rover.ino` and `dashboard.h` in a folder named `Rover`, then upload to the ESP32 DevKit (board: *ESP32 Dev Module*).
3. Put `ESP32_S3_Work.ino` in a folder named `ESP32_S3_Work`, then upload to the ESP32-S3 camera board.
4. Before uploading, replace the Wi-Fi name and passwords in the code with your own.

### 3. Laptop server

```bash
pip install -r requirements.txt
python web_app.py
```

Set the camera and rover IP addresses in `web_app.py` (or with the `CAM_IP` and `ROVER_IP` environment variables). The laptop, camera and rover must be on the **same Wi-Fi network**. Then open `http://<laptop-ip>:5000` in a phone or laptop browser.

---

## Limitations and future work

- The live camera was tested with dataset images shown on a phone screen, and the robot was tested indoors. Validation in real paddy fields is the next step.
- Soil and water percentages are calibrated relative values, not volumetric water content.
- Planned work: field validation, a confidence threshold and a "no leaf" class, a lighter on-robot model, more diseases and field images, a waterproof body, a larger battery and GPS, and a lower-cost camera module.

---

## Acknowledgements

We thank our supervisor, Dr. Nazmun Nahid, our co-supervisor, Nuzhat Tabassum Progga, the farmers who took part in our survey, the UAP faculty members who gave feedback, and Prof. Md. Atiqur Rahman Khokon (Plant Pathology, Bangladesh Agricultural University) for his expert review.
