# KrishiBot – Bill of Materials and Cost

All prices are in Bangladeshi Taka (BDT). Source: Table 6.2 of the thesis report.

## Itemised cost of the final prototype

| No. | Item | Qty | Unit cost | Total |
|---|---|---|---|---|
| 1 | ESP32 development board (Wi-Fi) | 1 | 700 | 700 |
| 2 | Soil-moisture sensor (analog, capacitive) | 1 | 150 | 150 |
| 3 | DHT22 temperature and humidity sensor | 1 | 180 | 180 |
| 4 | Water-level sensor (analog) | 1 | 120 | 120 |
| 5 | HC-SR04 ultrasonic sensor | 1 | 110 | 110 |
| 6 | L298N motor driver | 1 | 200 | 200 |
| 7 | Additional DC geared (BO) motors | 2 | 150 | 300 |
| 8 | SG90 servo motors | 2 | 150 | 300 |
| 9 | 5 V mini submersible water pump | 1 | 200 | 200 |
| 10 | Relay module (single-channel) | 1 | 80 | 80 |
| 11 | LiPo battery (11.1 V 3S, 1100 mAh, 30C, T connector) | 1 | 1,200 | 1,200 |
| 12 | Buck converter (5 V DC–DC) | 1 | 150 | 150 |
| 13 | Robot chassis kit with 4 wheels and 2 BO motors | 1 | 900 | 900 |
| 14 | Seed hopper and dispenser mechanism | 1 | 250 | 250 |
| 15 | Water tank, pipe and nozzle | 1 | 300 | 300 |
| 16 | Jumper wires, PCB and miscellaneous electronics | — | — | 780 |
| 17 | Software, libraries and cloud GPU (free / open-source) | — | 0 | 0 |
| | **Subtotal: rover parts** | | | **5,920** |
| 18 | ESP32-S3-N16R8 camera board with OV3660 sensor | 1 | 1,200 | 1,200 |
| 19 | Robot body (4.75 mm PVC foam board) | 1 | 200 | 200 |
| | **Total** | | | **7,320** |

The laptop used as the AI server is the team's existing computer and is not included.

## Cost by category (rover parts)

| Category | Cost |
|---|---|
| Controller (ESP32) | 700 |
| Sensors | 560 |
| Actuators and drivers | 1,080 |
| Power system | 1,350 |
| Mechanical parts | 1,450 |
| Wiring and miscellaneous | 780 |
| **Total rover parts** | **5,920** |

## Pin connections (rover ESP32)

| Component | ESP32 pin | Note |
|---|---|---|
| Left motor (L298N) | EN 25, IN 33 / 32 | PWM 5 kHz |
| Right motor (L298N) | EN 26, IN 27 / 22 | PWM 5 kHz |
| HC-SR04 ultrasonic | TRIG 16, ECHO 17 | Echo through a voltage divider (5 V → 3.3 V) |
| DHT22 | 4 | |
| Water-level sensor | 34 | ADC1 (ADC2 cannot be used while Wi-Fi is on) |
| Soil-moisture sensor | 35 | ADC1 |
| Seed-gate servo | 18 | 10° closed, 90° open |
| Sensor-arm servo | 19 | 0° raised, 100° lowered |
| Pump relay | 23 | Active-low |
