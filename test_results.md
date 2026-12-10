# KrishiBot – Test Results

## Functional tests of the integrated system

| Test | Function | Expected result | Result |
|---|---|---|---|
| T1 | Manual driving | Rover moves in the chosen direction while the button is held | Pass |
| T2 | Hold-to-drive stop | Rover stops when the button is released | Pass |
| T3 | Obstacle avoidance | Rover drives and avoids obstacles (closer than 25 cm); manual buttons disabled except Stop | Pass |
| T4 | Continuous sensing | Temperature, humidity and distance update on the dashboard | Pass (e.g. 26.9 °C, 61.8 %RH) |
| T5 | Arm-based measurement | Rover stops, lowers arm, reads soil and water, raises arm | Pass |
| T6 | Water pump | Pump follows on / off, timed run and schedule | Pass |
| T7 | Seed dropper | Gate moves to the set angle; requested seeds are dispensed | Pass |
| T8 | Live camera | Live video with the AI result on the dashboard | Pass (mostly 15–26 fps) |
| T9 | Control without internet | Dashboard and all commands work on a local Wi-Fi network only | Pass |
| T10 | Access control | Login is required; access only with correct credentials | Pass |

**All 10 tests passed.**

## Safety behaviour

- While a drive button is held, the phone sends a command every 150 ms.
- Each command is valid for only 400 ms, so the rover stops by itself if the button is released or Wi-Fi is lost.
- The AI only displays the diagnosis; it does not control the robot.

## Live disease detection (ViT-B/16 on the laptop CPU)

| Item | Result |
|---|---|
| Inference time per image | about 304–368 ms (≈ 330 ms) |
| AI updates | about 1 per second |
| Video frame rate | 15–26 fps |
| Example results | Rice 97.15 %, Bacterial Leaf Blight 88.99 %, Rice Blast 57.28 % |

## Test conditions and limitations

- Diseased rice plants were not available in Dhaka during the off-season, so the live camera was
  tested with dataset images shown on a second phone screen. Screen glare lowers the confidence.
- The robot was tested indoors on a hard, dry floor.
- Validation in a real paddy field is planned as future work.
