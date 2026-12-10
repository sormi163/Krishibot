/*
 * ============================================================
 *  AGRI ROVER - Main controller (ESP32 30-pin DevKit)
 * ============================================================
 *  - Web dashboard served by the ESP32 (page is in dashboard.h)
 *  - Also controlled by the combined Python dashboard (web_app.py)
 *  - Login protected (username + password)
 *  - Joins your Wi-Fi (also keeps its own Wi-Fi "AgriRover")
 *  - Manual driving + automatic obstacle avoidance (HC-SR04)
 *  - DHT22 temperature & humidity
 *  - Water pump on a relay: manual, timed, or automatic schedule
 *  - Water level + soil moisture sensors on a servo arm (measure on demand)
 *  - Seed-drop servo: "drop now", every N minutes, or daily at a time
 *
 *  Arduino IDE setup
 *   Board:      "ESP32 Dev Module"
 *   Libraries:  ESP32Servo (by Kevin Harrington)  - keep it up to date
 *               DHT sensor library (by Adafruit)
 *               Adafruit Unified Sensor
 *   The sketch folder must be named "finalesp" and contain BOTH
 *   finalesp.ino and dashboard.h
 *
 *  What was fixed in this version
 *   1. Servos did not move: the motor PWM and the servo PWM were
 *      fighting over the same ESP32 PWM channels/timers. Servos are
 *      now attached FIRST and the motors use their own channels.
 *   2. The clock was never started (configTime was missing), so the
 *      "daily at a set time" seed schedule could never run.
 *   3. Servo attach result is printed so a failure is easy to see.
 * ============================================================
 */

#include <WiFi.h>
#include <WebServer.h>
#include <Preferences.h>
#include <ESP32Servo.h>
#include <DHT.h>
#include <time.h>
#include "dashboard.h"

// ===================== USER SETTINGS =====================
const char* HOTSPOT_SSID = "Tech Home";           // 2.4 GHz Wi-Fi
const char* HOTSPOT_PASS = "robotech";
const char* AP_SSID      = "AgriRover";
const char* AP_PASS      = "rover12345";
const char* DASH_USER    = "admin";               // dashboard login
const char* DASH_PASS    = "agri2026";            // dashboard password

const long  GMT_OFFSET_SEC = 6 * 3600;            // Bangladesh (Dhaka) = UTC+6

// Relay module: most relay boards are ACTIVE LOW (pump ON when pin is LOW).
// Set to false if your relay turns ON when the pin is HIGH.
const bool  PUMP_ACTIVE_LOW = true;

// Driving
const int   OBSTACLE_CM = 25;     // stop and turn when an obstacle is closer than this (cm)
const int   DRIVE_SPEED = 200;    // 0-255
const int   TURN_SPEED  = 170;    // 0-255

// Servos
const int   SEED_CLOSED_ANGLE = 10;
const int   SEED_OPEN_ANGLE   = 90;
const int   SEED_OPEN_MS      = 700;   // gate open time per seed
const int   SEED_GAP_MS       = 600;   // pause between seeds
const int   ARM_PARK_ANGLE    = 0;     // arm raised (sensors out of water/soil)
const int   ARM_DIP_ANGLE     = 100;   // arm lowered (sensors in water/soil)

const int   SENSOR_SETTLE_MS  = 2000;  // wait after lowering the arm before reading

// Sensor calibration - CHANGE these after you test your own sensors.
// Use the dashboard button "Read sensors now" to see the raw numbers:
//   hold the sensor in air -> note the number (DRY)
//   put it in water / wet soil -> note the number (WET)
// It works whichever way your sensor goes (dry can be higher OR lower than wet).
const int   WATER_DRY_RAW = 0;       // ADC reading with water probe in air
const int   WATER_WET_RAW = 2800;    // ADC reading with water probe fully in water
const int   SOIL_DRY_RAW  = 3200;    // soil sensor reading in dry air (capacitive: high = dry)
const int   SOIL_WET_RAW  = 1400;    // soil sensor reading in water (capacitive: low = wet)

// ===================== PINS (ESP32 30-pin) =====================
#define MOTOR_L_EN   25   // PWM  - left motor speed
#define MOTOR_L_IN1  33   //      - left motor direction
#define MOTOR_L_IN2  32
#define MOTOR_R_EN   26   // PWM  - right motor speed
#define MOTOR_R_IN3  27   //      - right motor direction
#define MOTOR_R_IN4  22
#define TRIG_PIN     16   // HC-SR04 trigger
#define ECHO_PIN     17   // HC-SR04 echo (through voltage divider!)
#define DHT_PIN       4   // DHT22 data
#define DHT_TYPE    DHT22
#define PUMP_PIN     23   // relay IN
#define SEED_PIN     18   // seed-drop servo signal
#define ARM_PIN      19   // sensor-arm servo signal
#define WATER_PIN    34   // water level sensor A0 (analog, input only)
#define SOIL_PIN     35   // soil moisture sensor A0 (analog, input only)

// Motor PWM channels. Channels 8 and 9 are kept away from the channels
// the servo library claims automatically (it starts from channel 0).
#define MOTOR_L_CH    8
#define MOTOR_R_CH    9

// ===================== GLOBAL OBJECTS =====================
WebServer server(80);
Preferences prefs;
DHT dht(DHT_PIN, DHT_TYPE);
Servo seedServo;
Servo armServo;

struct Settings {
  bool seedEnabled;
  int  seedMode;        // 0 = every N minutes, 1 = daily at HH:MM
  int  seedEveryMin;
  int  seedCount;       // seeds per drop event
  int  seedHour;
  int  seedMinute;
  bool pumpAutoEnabled;
  int  pumpEveryMin;
  int  pumpRunSec;
  char camUrl[100];
};
Settings cfg;

// Live sensor values
float distanceCm = -1;
float tempC      = NAN;
float humidity   = NAN;
int   waterPercent = 0;
int   soilPercent  = 0;
float soilRaw      = 0;
float waterRaw     = 0;

// Driving
bool     autoMode    = false;
char     manualDir   = 's';        // f, b, l, r, s
uint32_t manualUntil = 0;          // manual command stops if the browser stops sending
enum AutoState { A_FORWARD, A_REVERSE, A_TURN };
AutoState aState = A_FORWARD;
uint32_t  aUntil = 0;

// Pump
bool     pumpOn      = false;
uint32_t pumpStopAt  = 0;          // 0 = no timed run
uint32_t lastPumpAuto = 0;

// Seed dropper
int      seedRemaining = 0;
bool     seedGateOpen  = false;
uint32_t seedNextAt    = 0;
uint32_t lastSeedInterval = 0;
int      lastDailyYday = -1;

// Timers
uint32_t lastUltrasonic = 0;
uint32_t lastDht        = 0;
uint32_t lastTimeCheck  = 0;
bool     timeSynced     = false;

// ===================== PWM HELPERS (ESP32 Arduino core 2.x and 3.x) =====================
void pwmSetup(int pin, int channel) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttach(pin, 5000, 8);          // 5 kHz, 8-bit (core 3 picks the channel itself)
#else
  ledcSetup(channel, 5000, 8);
  ledcAttachPin(pin, channel);
#endif
}

void pwmWrite(int pin, int channel, int value) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(pin, value);
#else
  ledcWrite(channel, value);
#endif
}

// ===================== MOTORS =====================
// speed range -255 .. 255 (negative = backwards)
void motors(int left, int right) {
  left  = constrain(left, -255, 255);
  right = constrain(right, -255, 255);
  digitalWrite(MOTOR_L_IN1, left > 0);
  digitalWrite(MOTOR_L_IN2, left < 0);
  pwmWrite(MOTOR_L_EN, MOTOR_L_CH, abs(left));
  digitalWrite(MOTOR_R_IN3, right > 0);
  digitalWrite(MOTOR_R_IN4, right < 0);
  pwmWrite(MOTOR_R_EN, MOTOR_R_CH, abs(right));
}

void driveCommand(char c) {
  switch (c) {
    case 'f': motors( DRIVE_SPEED,  DRIVE_SPEED); break;
    case 'b': motors(-DRIVE_SPEED, -DRIVE_SPEED); break;
    case 'l': motors(-TURN_SPEED,   TURN_SPEED);  break;   // turn left in place
    case 'r': motors( TURN_SPEED,  -TURN_SPEED);  break;   // turn right in place
    default:  motors(0, 0);
  }
}

// ===================== ULTRASONIC =====================
float readDistanceCm() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);
  long echo = pulseIn(ECHO_PIN, HIGH, 25000);   // 25 ms timeout = about 4 m
  if (echo == 0) return -1;                     // nothing in range
  return echo * 0.0343 / 2.0;
}

// ===================== AUTOMATIC OBSTACLE AVOIDANCE =====================
// Drive forward. If something is close: back up, turn right, continue.
void autoDriveStep() {
  uint32_t now = millis();
  switch (aState) {
    case A_FORWARD:
      if (distanceCm > 0 && distanceCm < OBSTACLE_CM) {
        aState = A_REVERSE;
        aUntil = now + 600;
      } else {
        motors(DRIVE_SPEED, DRIVE_SPEED);
      }
      break;
    case A_REVERSE:
      motors(-DRIVE_SPEED, -DRIVE_SPEED);
      if (now >= aUntil) { aState = A_TURN; aUntil = now + 700; }
      break;
    case A_TURN:
      motors(TURN_SPEED, -TURN_SPEED);
      if (now >= aUntil) aState = A_FORWARD;
      break;
  }
}

// ===================== DHT22 =====================
void readDht() {
  float t = dht.readTemperature();
  float h = dht.readHumidity();
  if (!isnan(t)) tempC = t;
  if (!isnan(h)) humidity = h;
}

// ===================== PUMP =====================
void setPump(bool on) {
  pumpOn = on;
  bool level = PUMP_ACTIVE_LOW ? !on : on;
  digitalWrite(PUMP_PIN, level ? HIGH : LOW);
}

void runPumpFor(int seconds) {
  setPump(true);
  pumpStopAt = millis() + (uint32_t)seconds * 1000UL;
}

// ===================== WATER + SOIL MOISTURE ON THE SERVO ARM =====================
// Blocking for about 2 seconds, so the rover stops while measuring.
void measureWaterAndSoil() {
  motors(0, 0);
  armServo.write(ARM_DIP_ANGLE);
  delay(SENSOR_SETTLE_MS);                      // let the arm and sensors settle

  long wSum = 0, sSum = 0;
  const int N = 20;
  for (int i = 0; i < N; i++) {
    wSum += analogRead(WATER_PIN);
    sSum += analogRead(SOIL_PIN);
    delay(20);
  }
  armServo.write(ARM_PARK_ANGLE);

  float wRaw = wSum / (float)N;
  waterRaw   = wRaw;
  soilRaw    = sSum / (float)N;
  Serial.printf("Measured raw: water=%.0f soil=%.0f\n", waterRaw, soilRaw);

  float wPct = (wRaw - WATER_DRY_RAW) * 100.0 / (WATER_WET_RAW - WATER_DRY_RAW);
  waterPercent = constrain((int)wPct, 0, 100);

  float sPct = (SOIL_DRY_RAW - soilRaw) * 100.0 / (SOIL_DRY_RAW - SOIL_WET_RAW);
  soilPercent = constrain((int)sPct, 0, 100);   // 0 % = dry, 100 % = wet
}

// ===================== SEED DROPPER (non-blocking) =====================
void startSeedDrop(int count) {
  seedRemaining += count;
  if (seedNextAt < millis()) seedNextAt = millis();
}

void seedUpdate() {
  if (seedRemaining <= 0) return;
  uint32_t now = millis();
  if (now < seedNextAt) return;

  if (!seedGateOpen) {
    seedServo.write(SEED_OPEN_ANGLE);
    Serial.println("Seed gate OPEN");
    seedGateOpen = true;
    seedNextAt = now + SEED_OPEN_MS;
  } else {
    seedServo.write(SEED_CLOSED_ANGLE);
    Serial.println("Seed gate CLOSED, remaining " + String(seedRemaining - 1));
    seedGateOpen = false;
    seedRemaining--;
    seedNextAt = now + SEED_GAP_MS;
  }
}

// ===================== TIME =====================
String timeString() {
  struct tm t;
  if (!timeSynced || !getLocalTime(&t, 0)) return "not synced";
  char buf[8];
  strftime(buf, sizeof(buf), "%H:%M", &t);
  return String(buf);
}

// ===================== AUTOMATIC SCHEDULES =====================
void checkSchedules() {
  uint32_t now = millis();

  // Pump automatic run
  if (cfg.pumpAutoEnabled && !pumpOn &&
      now - lastPumpAuto >= (uint32_t)cfg.pumpEveryMin * 60000UL) {
    lastPumpAuto = now;
    runPumpFor(cfg.pumpRunSec);
  }

  // Seed drop schedule
  if (cfg.seedEnabled) {
    if (cfg.seedMode == 0) {                                   // every N minutes
      if (now - lastSeedInterval >= (uint32_t)cfg.seedEveryMin * 60000UL) {
        lastSeedInterval = now;
        startSeedDrop(cfg.seedCount);
      }
    } else if (timeSynced) {                                   // daily at HH:MM
      struct tm t;
      if (getLocalTime(&t, 0) &&
          t.tm_hour == cfg.seedHour && t.tm_min == cfg.seedMinute &&
          t.tm_yday != lastDailyYday) {
        lastDailyYday = t.tm_yday;
        startSeedDrop(cfg.seedCount);
      }
    }
  }
}

// ===================== SETTINGS (saved in flash) =====================
void loadSettings() {
  prefs.begin("agri", true);
  cfg.seedEnabled     = prefs.getBool("seedEn", false);
  cfg.seedMode        = prefs.getInt("seedMode", 0);
  cfg.seedEveryMin    = prefs.getInt("seedEvery", 60);
  cfg.seedCount       = prefs.getInt("seedCnt", 1);
  cfg.seedHour        = prefs.getInt("seedH", 7);
  cfg.seedMinute      = prefs.getInt("seedM", 0);
  cfg.pumpAutoEnabled = prefs.getBool("pumpEn", false);
  cfg.pumpEveryMin    = prefs.getInt("pumpEvery", 120);
  cfg.pumpRunSec      = prefs.getInt("pumpSec", 10);
  String cam          = prefs.getString("cam", "");
  strncpy(cfg.camUrl, cam.c_str(), sizeof(cfg.camUrl) - 1);
  cfg.camUrl[sizeof(cfg.camUrl) - 1] = 0;
  prefs.end();
}

void saveSettings() {
  prefs.begin("agri", false);
  prefs.putBool("seedEn", cfg.seedEnabled);
  prefs.putInt("seedMode", cfg.seedMode);
  prefs.putInt("seedEvery", cfg.seedEveryMin);
  prefs.putInt("seedCnt", cfg.seedCount);
  prefs.putInt("seedH", cfg.seedHour);
  prefs.putInt("seedM", cfg.seedMinute);
  prefs.putBool("pumpEn", cfg.pumpAutoEnabled);
  prefs.putInt("pumpEvery", cfg.pumpEveryMin);
  prefs.putInt("pumpSec", cfg.pumpRunSec);
  prefs.putString("cam", cfg.camUrl);
  prefs.end();
}

// ===================== WIFI =====================
void connectWiFi() {
  WiFi.mode(WIFI_AP_STA);
  WiFi.setSleep(false);
  // The rover keeps its own Wi-Fi so you can always reach it directly.
  WiFi.softAP(AP_SSID, AP_PASS, 1, false, 4);
  Serial.println("Rover AP: " + String(AP_SSID));
  Serial.println("AP dashboard: http://" + WiFi.softAPIP().toString());

  if (strlen(HOTSPOT_SSID) > 0) {
    WiFi.begin(HOTSPOT_SSID, HOTSPOT_PASS);
    Serial.print("Trying configured Wi-Fi");
    uint32_t start = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - start < 15000) {
      delay(350); Serial.print(".");
    }
    Serial.println();
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("STA connected. Dashboard: http://" + WiFi.localIP().toString());
    // Start the clock (needs internet on this Wi-Fi). Without this the
    // "daily at a set time" seed schedule can never run.
    configTime(GMT_OFFSET_SEC, 0, "pool.ntp.org", "time.nist.gov");
  } else {
    Serial.println("STA not connected; use AgriRover AP at http://192.168.4.1");
  }
}

// ===================== WEB HANDLERS =====================
bool loggedIn() {
  if (!server.authenticate(DASH_USER, DASH_PASS)) {
    server.requestAuthentication();
    return false;
  }
  return true;
}

String fmt(float v, int dec) {
  return isnan(v) ? String("null") : String(v, dec);
}

void handleRoot() {
  if (!loggedIn()) return;
  server.send(200, "text/html; charset=utf-8", DASH_PAGE);
}

void handleStatus() {
  if (!loggedIn()) return;
  String j = "{";
  j += "\"mode\":\"" + String(autoMode ? "auto" : "manual") + "\",";
  j += "\"dist\":" + (distanceCm < 0 ? String("null") : String(distanceCm, 1)) + ",";
  j += "\"temp\":" + fmt(tempC, 1) + ",";
  j += "\"hum\":" + fmt(humidity, 1) + ",";
  j += "\"water\":" + String(waterPercent) + ",";
  j += "\"soil\":" + String(soilPercent) + ",";
  j += "\"waterRaw\":" + String(waterRaw, 0) + ",";
  j += "\"soilRaw\":" + String(soilRaw, 0) + ",";
  j += "\"pump\":" + String(pumpOn ? 1 : 0) + ",";
  j += "\"seed\":" + String(seedRemaining) + ",";
  j += "\"time\":\"" + timeString() + "\",";
  j += "\"cfg\":{";
  j += "\"seedEn\":" + String(cfg.seedEnabled ? 1 : 0) + ",";
  j += "\"seedMode\":" + String(cfg.seedMode) + ",";
  j += "\"seedEvery\":" + String(cfg.seedEveryMin) + ",";
  j += "\"seedCnt\":" + String(cfg.seedCount) + ",";
  j += "\"seedH\":" + String(cfg.seedHour) + ",";
  j += "\"seedM\":" + String(cfg.seedMinute) + ",";
  j += "\"pumpEn\":" + String(cfg.pumpAutoEnabled ? 1 : 0) + ",";
  j += "\"pumpEvery\":" + String(cfg.pumpEveryMin) + ",";
  j += "\"pumpSec\":" + String(cfg.pumpRunSec) + ",";
  j += "\"cam\":\"" + String(cfg.camUrl) + "\"";
  j += "}}";
  server.send(200, "application/json", j);
}

void handleMode() {
  if (!loggedIn()) return;
  autoMode = (server.arg("m") == "auto");
  aState = A_FORWARD;
  motors(0, 0);
  server.send(200, "text/plain", autoMode ? "AUTO" : "MANUAL");
}

void handleDrive() {
  if (!loggedIn()) return;
  if (!autoMode) {
    String d = server.arg("d");
    manualDir = d.length() ? d[0] : 's';
    manualUntil = millis() + 400;    // auto-stop if the button is released / connection lost
  }
  server.send(200, "text/plain", "OK");
}

void handlePump() {
  if (!loggedIn()) return;
  if (server.hasArg("sec")) {
    int sec = constrain(server.arg("sec").toInt(), 1, 600);
    runPumpFor(sec);
  } else {
    pumpStopAt = 0;
    setPump(server.arg("on") == "1");
  }
  server.send(200, "text/plain", "OK");
}

void handleSeed() {
  if (!loggedIn()) return;
  int n = constrain(server.arg("n").toInt(), 1, 20);
  startSeedDrop(n);
  Serial.println("Drop requested: " + String(n));
  server.send(200, "text/plain", "OK");
}

void handleMeasure() {
  if (!loggedIn()) return;
  measureWaterAndSoil();
  server.send(200, "text/plain", "OK");
}

// Instant raw reading (0-4095) WITHOUT moving the arm. Used for calibration.
void handleSensorRaw() {
  if (!loggedIn()) return;
  long w = 0, sl = 0;
  const int N = 16;
  for (int i = 0; i < N; i++) {
    w  += analogRead(WATER_PIN);
    sl += analogRead(SOIL_PIN);
    delay(5);
  }
  Serial.printf("Raw now: water=%ld soil=%ld\n", w / N, sl / N);
  server.send(200, "application/json",
              "{\"water\":" + String(w / N) + ",\"soil\":" + String(sl / N) + "}");
}

void handleSettings() {
  if (!loggedIn()) return;
  cfg.seedEnabled     = (server.arg("seedEn") == "1");
  cfg.seedMode        = server.arg("seedMode").toInt() ? 1 : 0;
  cfg.seedEveryMin    = constrain(server.arg("seedEvery").toInt(), 1, 1440);
  cfg.seedCount       = constrain(server.arg("seedCnt").toInt(), 1, 20);
  cfg.seedHour        = constrain(server.arg("seedH").toInt(), 0, 23);
  cfg.seedMinute      = constrain(server.arg("seedM").toInt(), 0, 59);
  cfg.pumpAutoEnabled = (server.arg("pumpEn") == "1");
  cfg.pumpEveryMin    = constrain(server.arg("pumpEvery").toInt(), 1, 1440);
  cfg.pumpRunSec      = constrain(server.arg("pumpSec").toInt(), 1, 600);

  // Camera URL is optional now (the Python dashboard handles the camera).
  // Quotes and backslashes are removed so they cannot break the status JSON.
  String cam = server.arg("cam");
  cam.replace("\"", "");
  cam.replace("\\", "");
  strncpy(cfg.camUrl, cam.c_str(), sizeof(cfg.camUrl) - 1);
  cfg.camUrl[sizeof(cfg.camUrl) - 1] = 0;

  lastPumpAuto     = millis();   // restart the timers with the new values
  lastSeedInterval = millis();
  saveSettings();
  server.send(200, "text/plain", "Settings saved");
}

void handleServoTest() {
  if (!loggedIn()) return;
  int a = constrain(server.arg("a").toInt(), 0, 180);
  seedServo.write(a);
  Serial.println("Servo test angle " + String(a));
  server.send(200, "text/plain", "Seed servo moved to " + String(a));
}

// ===================== SETUP =====================
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println();
  Serial.println("Agri Rover starting...");

  // ---- 1. SERVOS FIRST (this order is the fix) ----
  // Reserve the PWM timers for the servo library, then attach both servos
  // before anything else touches the ESP32 PWM hardware.
  ESP32PWM::allocateTimer(0);
  ESP32PWM::allocateTimer(1);
  ESP32PWM::allocateTimer(2);
  ESP32PWM::allocateTimer(3);

  seedServo.setPeriodHertz(50);
  armServo.setPeriodHertz(50);
  int seedCh = seedServo.attach(SEED_PIN, 500, 2400);
  int armCh  = armServo.attach(ARM_PIN, 500, 2400);
  Serial.println(seedCh ? "Seed servo attached on GPIO " + String(SEED_PIN)
                        : "ERROR: seed servo failed to attach");
  Serial.println(armCh  ? "Arm servo attached on GPIO "  + String(ARM_PIN)
                        : "ERROR: arm servo failed to attach");
  seedServo.write(SEED_CLOSED_ANGLE);
  armServo.write(ARM_PARK_ANGLE);

  // ---- 2. Motor pins and PWM (on their own channels) ----
  pinMode(MOTOR_L_IN1, OUTPUT);
  pinMode(MOTOR_L_IN2, OUTPUT);
  pinMode(MOTOR_R_IN3, OUTPUT);
  pinMode(MOTOR_R_IN4, OUTPUT);
  pwmSetup(MOTOR_L_EN, MOTOR_L_CH);
  pwmSetup(MOTOR_R_EN, MOTOR_R_CH);
  motors(0, 0);

  // ---- 3. Sensors ----
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  analogSetAttenuation(ADC_11db);       // reads up to about 3.3 V
  dht.begin();

  // ---- 4. Pump (set the level BEFORE output mode so the relay does not click on at boot) ----
  digitalWrite(PUMP_PIN, PUMP_ACTIVE_LOW ? HIGH : LOW);
  pinMode(PUMP_PIN, OUTPUT);
  setPump(false);

  // ---- 5. Settings, Wi-Fi, web server ----
  loadSettings();
  connectWiFi();

  server.on("/", handleRoot);
  server.on("/api/status", handleStatus);
  server.on("/api/mode", handleMode);
  server.on("/api/drive", handleDrive);
  server.on("/api/pump", handlePump);
  server.on("/api/seed", handleSeed);
  server.on("/api/measure", handleMeasure);
  server.on("/api/settings", handleSettings);
  server.on("/api/servotest", handleServoTest);
  server.on("/api/sensorraw", handleSensorRaw);
  server.begin();

  lastPumpAuto = millis();
  lastSeedInterval = millis();
  Serial.println("Agri Rover ready");
}

// ===================== LOOP =====================
void loop() {
  server.handleClient();
  uint32_t now = millis();

  // 1. Ultrasonic every 60 ms
  if (now - lastUltrasonic >= 60) {
    lastUltrasonic = now;
    distanceCm = readDistanceCm();
  }

  // 2. DHT22 every 2.5 s (DHT22 needs at least 2 s between reads)
  if (now - lastDht >= 2500) {
    lastDht = now;
    readDht();
  }

  // 3. Clock status once a second
  if (now - lastTimeCheck >= 1000) {
    lastTimeCheck = now;
    struct tm t;
    timeSynced = getLocalTime(&t, 0) && t.tm_year > 120;
  }

  // 4. Driving
  if (autoMode) {
    autoDriveStep();
  } else if (millis() < manualUntil) {
    driveCommand(manualDir);
  } else {
    motors(0, 0);
  }

  // 5. Timed pump stop
  if (pumpStopAt && millis() >= pumpStopAt) {
    setPump(false);
    pumpStopAt = 0;
  }

  // 6. Automatic schedules and seed dropper
  checkSchedules();
  seedUpdate();
}
