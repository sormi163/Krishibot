# KrishiBot – Sensor Calibration

## Units shown on the dashboard

| Sensor | Value shown | Unit |
|---|---|---|
| DHT22 | Temperature | °C |
| DHT22 | Humidity | %RH (relative humidity) |
| HC-SR04 | Obstacle distance | cm |
| Soil-moisture sensor | Soil moisture | % (calibrated relative value) |
| Water-level sensor | Water level | % (calibrated relative value) |

## How the soil and water percentages are calculated

The ESP32 reads each analog sensor with its 12-bit ADC, which gives a raw value from 0 to 4095 (about 0 V to 3.3 V).
The raw value is converted to a percentage using two calibration points, a dry reading and a wet reading:

| Sensor | Dry raw value (0 %) | Wet raw value (100 %) |
|---|---|---|
| Soil moisture (capacitive) | 3200 | 1400 |
| Water level | 0 | 2800 |

Values in between are scaled linearly, and the result is limited to 0–100 %:

```
soil %  = (3200 − raw) × 100 / (3200 − 1400)
water % = raw × 100 / 2800
```

Example: a soil raw value of 2300 gives (3200 − 2300) × 100 / 1800 = 50 %.

## Measurement procedure

When the user presses **Lower arm and measure**, the rover stops, the arm servo lowers to 100°,
waits 2 seconds for the readings to settle, averages 20 readings, and raises the arm back to 0°.

## Limitation

These percentages show how dry or wet the soil is relative to the calibration points.
They are **not** volumetric water content. Measuring true soil moisture would need a
calibration curve made with the gravimetric (oven-dry) method for each soil type, which is future work.

## Recalibrating

1. Open the dashboard and press **Read sensors now (arm stays up)**.
2. Note the raw value with the probe in air (dry) and in water or wet soil (wet).
3. Update `SOIL_DRY_RAW`, `SOIL_WET_RAW`, `WATER_DRY_RAW` and `WATER_WET_RAW` in `Rover.ino`.
