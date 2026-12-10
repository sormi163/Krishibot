
#include "esp_camera.h"
#include <WiFi.h>
#include <WebServer.h>
#include "esp_http_server.h"

// ========================================
// WIFI SETTINGS
// ========================================
const char *wifi_ssid = "Tech Home";
const char *wifi_password = "robotech";

// ========================================
// ESP32-S3 + OV3660 CAMERA PINS
// ========================================
#define PWDN_GPIO_NUM -1
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 15
#define SIOD_GPIO_NUM 4
#define SIOC_GPIO_NUM 5

#define Y9_GPIO_NUM 16
#define Y8_GPIO_NUM 17
#define Y7_GPIO_NUM 18
#define Y6_GPIO_NUM 12
#define Y5_GPIO_NUM 10
#define Y4_GPIO_NUM 8
#define Y3_GPIO_NUM 9
#define Y2_GPIO_NUM 11

#define VSYNC_GPIO_NUM 6
#define HREF_GPIO_NUM 7
#define PCLK_GPIO_NUM 13

// ========================================
// HTTP SERVERS
// ========================================
WebServer server(80);
httpd_handle_t stream_httpd = NULL;

int vflipState = 1;
int hmirrorState = 1;

// ========================================
// CAMERA STREAM HANDLER
// Dedicated server on port 81
// ========================================
static esp_err_t stream_handler(httpd_req_t *req) {

  camera_fb_t *fb = NULL;
  esp_err_t res = ESP_OK;

  char part_buf[128];

  httpd_resp_set_type(
    req,
    "multipart/x-mixed-replace;boundary=frame");

  httpd_resp_set_hdr(
    req,
    "Access-Control-Allow-Origin",
    "*");

  httpd_resp_set_hdr(
    req,
    "Cache-Control",
    "no-cache");

  while (true) {

    fb = esp_camera_fb_get();

    if (!fb) {
      Serial.println("Camera capture failed");
      res = ESP_FAIL;
      break;
    }

    size_t hlen = snprintf(
      part_buf,
      sizeof(part_buf),
      "--frame\r\n"
      "Content-Type: image/jpeg\r\n"
      "Content-Length: %u\r\n\r\n",
      (unsigned int)fb->len);

    res = httpd_resp_send_chunk(
      req,
      part_buf,
      hlen);

    if (res == ESP_OK) {
      res = httpd_resp_send_chunk(
        req,
        (const char *)fb->buf,
        fb->len);
    }

    if (res == ESP_OK) {
      res = httpd_resp_send_chunk(
        req,
        "\r\n",
        2);
    }

    esp_camera_fb_return(fb);
    fb = NULL;

    if (res != ESP_OK) {
      break;
    }

    vTaskDelay(1);
  }

  if (fb) {
    esp_camera_fb_return(fb);
  }

  return res;
}

// ========================================
// START STREAM SERVER
// ========================================
void startStreamServer() {

  httpd_config_t config = HTTPD_DEFAULT_CONFIG();

  config.server_port = 81;
  config.ctrl_port = 32769;
  config.max_open_sockets = 4;
  config.stack_size = 8192;
  config.lru_purge_enable = true;

  httpd_uri_t stream_uri = {};

  stream_uri.uri = "/stream";
  stream_uri.method = HTTP_GET;
  stream_uri.handler = stream_handler;
  stream_uri.user_ctx = NULL;

  if (httpd_start(&stream_httpd, &config) == ESP_OK) {

    httpd_register_uri_handler(
      stream_httpd,
      &stream_uri);

    Serial.println("Stream server started on port 81");
  } else {
    Serial.println("Stream server failed!");
  }
}

// ========================================
// CAMERA CONTROL WEB PAGE
// ========================================
void handleRoot() {

  String html = R"rawliteral(
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>OV3660 Camera</title>

<style>
body {
    margin:0;
    padding:20px;
    background:#101827;
    color:white;
    font-family:Arial,sans-serif;
    text-align:center;
}
.container {
    max-width:900px;
    margin:auto;
}
img {
    width:100%;
    height:auto;
    border-radius:12px;
    border:2px solid #334155;
}
button {
    padding:12px 20px;
    margin:6px;
    border:0;
    border-radius:8px;
    background:#2563eb;
    color:white;
    font-size:15px;
}
</style>
</head>

<body>
<div class="container">

<h2>ESP32-S3 OV3660 Camera</h2>

<p>Rice Disease Detection Camera</p>

<button onclick="flip('v')">
Vertical Flip
</button>

<button onclick="flip('h')">
Horizontal Mirror
</button>

<img id="camera" alt="Camera stream">

</div>

<script>
const img = document.getElementById("camera");

img.src = "http://" + location.hostname + ":81/stream";

function flip(direction) {
    fetch("/flip?dir=" + direction)
    .catch(error => console.log(error));
}
</script>

</body>
</html>
)rawliteral";

  server.send(200, "text/html", html);
}

// ========================================
// FLIP CONTROL
// ========================================
void handleFlip() {

  sensor_t *s = esp_camera_sensor_get();

  if (s != NULL && server.hasArg("dir")) {

    String dir = server.arg("dir");

    if (dir == "v") {
      vflipState = !vflipState;
      s->set_vflip(s, vflipState);
    }

    else if (dir == "h") {
      hmirrorState = !hmirrorState;
      s->set_hmirror(s, hmirrorState);
    }
  }

  server.send(200, "text/plain", "OK");
}

// ========================================
// CAMERA INITIALIZATION
// ========================================
bool initializeCamera() {

  bool hasPSRAM = psramFound();

  Serial.printf(
    "PSRAM: %s\n",
    hasPSRAM ? "YES" : "NO");

  Serial.printf(
    "Free PSRAM: %u bytes\n",
    ESP.getFreePsram());

  camera_config_t config = {};

  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;

  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;

  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;

  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;

  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;

  config.xclk_freq_hz = 20000000;

  config.pixel_format = PIXFORMAT_JPEG;

  // Faster streaming
  config.frame_size = FRAMESIZE_QVGA;  // 320x240
  config.jpeg_quality = 20;

  // Use PSRAM
  config.fb_count = 2;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  config.grab_mode = CAMERA_GRAB_LATEST;

  config.fb_count = hasPSRAM ? 2 : 1;

  config.fb_location = hasPSRAM
                         ? CAMERA_FB_IN_PSRAM
                         : CAMERA_FB_IN_DRAM;

  config.grab_mode = hasPSRAM
                       ? CAMERA_GRAB_LATEST
                       : CAMERA_GRAB_WHEN_EMPTY;

  esp_err_t err = esp_camera_init(&config);

  if (err != ESP_OK) {

    Serial.printf(
      "Camera initialization failed: 0x%x\n",
      err);

    return false;
  }

  sensor_t *s = esp_camera_sensor_get();

  if (s != NULL) {

    s->set_vflip(s, vflipState);
    s->set_hmirror(s, hmirrorState);

    Serial.printf(
      "Camera PID: 0x%04X\n",
      s->id.PID);
  }

  Serial.println("Camera initialized successfully");

  return true;
}

// ========================================
// SETUP
// ========================================
void setup() {

  Serial.begin(115200);
  delay(1500);

  Serial.println();
  Serial.println("==============================");
  Serial.println("ESP32-S3 RICE CAMERA SYSTEM");
  Serial.println("==============================");

  if (!initializeCamera()) {
    Serial.println("Restarting in 5 seconds...");
    delay(5000);
    ESP.restart();
  }

  WiFi.mode(WIFI_STA);

  WiFi.setSleep(false);

  WiFi.begin(
    wifi_ssid,
    wifi_password);

  Serial.print("Connecting to Wi-Fi");

  while (WiFi.status() != WL_CONNECTED) {

    delay(500);
    Serial.print(".");
  }

  Serial.println();
  Serial.println("Wi-Fi connected!");

  Serial.print("ESP32 IP: ");
  Serial.println(WiFi.localIP());

  Serial.print("Control page: http://");
  Serial.println(WiFi.localIP());

  Serial.print("Camera stream: http://");
  Serial.print(WiFi.localIP());
  Serial.println(":81/stream");

  // Control server
  server.on("/", HTTP_GET, handleRoot);
  server.on("/flip", HTTP_GET, handleFlip);

  server.begin();

  // Separate streaming server
  startStreamServer();

  Serial.println("==============================");
  Serial.println("CAMERA SYSTEM READY");
  Serial.println("==============================");
}

// ========================================
// MAIN LOOP
// ========================================
void loop() {

  server.handleClient();

  delay(1);
}
