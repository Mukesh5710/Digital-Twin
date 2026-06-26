#include <WiFi.h>
#include <HTTPClient.h>
#include <DHT.h>

// ===== WIFI CONFIG =====
#define WIFI_SSID     "Mukesh"
#define WIFI_PASSWORD "mslm5710"

// ===== SERVER CONFIG =====
#define SERVER_IP   "10.144.221.161"
#define SERVER_PORT 5000

// ===== PINS =====
#define DHTPIN       4
#define DHTTYPE      DHT22
#define CURRENT_PIN  34

// ===== SYSTEM PARAMETERS =====
float nominalVoltage  = 12.0;
float expectedCurrent = 0.8;

// ===== OBJECTS =====
DHT dht(DHTPIN, DHTTYPE);

// ===== STATE =====
float    offset      = 0;
float    wearIndex   = 0;
unsigned long startTime = 0;
unsigned long lastSend  = 0;
unsigned long lastDHT   = 0;

// Cache last valid DHT readings so a bad read doesn't kill the loop
float cachedTemp     = 25.0;
float cachedHumidity = 50.0;

// ============================================================
// WiFi — blocking connect with full reset, max 20s timeout
// ============================================================
void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;

  Serial.println("\n[WiFi] Connecting...");
  WiFi.mode(WIFI_STA);
  WiFi.disconnect(true);
  delay(300);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED) {
    if (millis() - start > 20000) {          // 20-second hard timeout
      Serial.println("[WiFi] TIMEOUT — will retry next cycle");
      WiFi.disconnect(true);
      return;
    }
    delay(500);
    Serial.print(".");
  }

  Serial.println();
  Serial.print("[WiFi] Connected! IP: ");
  Serial.println(WiFi.localIP());
  Serial.print("[WiFi] RSSI: ");
  Serial.print(WiFi.RSSI());
  Serial.println(" dBm");
}

// ============================================================
void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n==== DTWIN FIXED START ====\n");

  dht.begin();
  delay(2000);   // DHT22 needs 2 s after power-on before first read

  startTime = millis();
  connectWiFi();

  // ===== CALIBRATION (NO LOAD!) =====
  Serial.println("[CAL] Calibrating ACS712 — remove load now...");
  delay(2000);

  float sum = 0;
  for (int i = 0; i < 500; i++) {   // more samples = cleaner offset
    sum += analogRead(CURRENT_PIN);
    delay(3);
  }
  offset = (sum / 500.0) * (3.3 / 4095.0);
  Serial.print("[CAL] Offset voltage: ");
  Serial.println(offset, 5);
  Serial.println("[CAL] Done — applying load now\n");
}

// ============================================================
void loop() {

  // ── WiFi watchdog ──────────────────────────────────────────
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WiFi] Lost — reconnecting...");
    connectWiFi();
    delay(1000);
    return;   // skip this loop tick, wait until reconnected
  }

  // ── Current (oversample 100x) ──────────────────────────────
  float sum = 0;
  for (int i = 0; i < 100; i++) {
    sum += analogRead(CURRENT_PIN);
    delayMicroseconds(200);
  }
  float raw       = sum / 100.0;
  float voltageADC = raw * (3.3 / 4095.0);
  float current   = (voltageADC - offset) / 0.100;
  if (current > -0.08 && current < 0.08) current = 0;  // tighter dead-band
  if (current < 0) current = 0;                         // clamp negatives

  // ── Voltage (estimated) ────────────────────────────────────
  float voltage = (current > 0.08) ? nominalVoltage : 0.0;

  // ── DHT22 — only read every 2.5 s (sensor spec) ───────────
  if (millis() - lastDHT >= 2500) {
    float t = dht.readTemperature();
    float h = dht.readHumidity();
    if (!isnan(t) && !isnan(h) && t > -40 && t < 80 && h >= 0 && h <= 100) {
      cachedTemp     = t;
      cachedHumidity = h;
    } else {
      Serial.println("[DHT] Bad read — using last valid values");
    }
    lastDHT = millis();
  }
  float temperature = cachedTemp;
  float humidity    = cachedHumidity;

  // ── Power ──────────────────────────────────────────────────
  float power = voltage * current;

  // ── Wear ───────────────────────────────────────────────────
  unsigned long runSec = (millis() - startTime) / 1000;
  float devWear = 0;
  if (current > 0.08) {
    devWear = abs(current - expectedCurrent) / expectedCurrent * 100.0;
  }
  wearIndex = min(100.0f,
                  (runSec * 0.01f) +
                  (devWear * 0.3f) +
                  10.0f);

  // ── Health ─────────────────────────────────────────────────
  float health = 100.0
                 - 15.0 * min(1.0f, current / 5.0f)
                 - 25.0 * min(1.0f, temperature / 65.0f)
                 - 40.0 * min(1.0f, wearIndex / 100.0f);
  health = constrain(health, 0.0, 100.0);

  // ── Fault ──────────────────────────────────────────────────
  int    fault  = 0;
  String reason = "NORMAL";
  if (temperature > 45)  { fault = 1; reason = "OVERTEMP";    }
  else if (current > 2)  { fault = 1; reason = "OVERCURRENT"; }
  else if (health < 50)  { fault = 1; reason = "LOW_HEALTH";  }

  // ── Serial status ──────────────────────────────────────────
  Serial.println("===== STATUS =====");
  Serial.print("I: ");   Serial.println(current, 3);
  Serial.print("T: ");   Serial.println(temperature, 1);
  Serial.print("H%: ");  Serial.println(humidity, 1);
  Serial.print("V: ");   Serial.println(voltage, 1);
  Serial.print("W: ");   Serial.println(wearIndex, 1);
  Serial.print("HP: ");  Serial.println(health, 1);
  Serial.print("F: ");   Serial.println(reason);
  Serial.print("RSSI: "); Serial.println(WiFi.RSSI());
  Serial.println("------------------");

  // ── Send every 1 s ─────────────────────────────────────────
  if (millis() - lastSend >= 1000) {
    lastSend = millis();

    // Build JSON payload
    String payload = "{";
    payload += "\"current\":"     + String(current,     3) + ",";
    payload += "\"voltage\":"     + String(voltage,     2) + ",";
    payload += "\"temperature\":" + String(temperature, 1) + ",";
    payload += "\"humidity\":"    + String(humidity,    1) + ",";
    payload += "\"power\":"       + String(power,       2) + ",";
    payload += "\"wear\":"        + String(wearIndex,   1) + ",";
    payload += "\"health\":"      + String(health,      1) + ",";
    payload += "\"fault\":"       + String(fault);
    payload += "}";

    // ── HTTP POST with retry (up to 3 attempts) ────────────
    bool sent = false;
    for (int attempt = 1; attempt <= 3 && !sent; attempt++) {

      if (WiFi.status() != WL_CONNECTED) {
        Serial.println("[HTTP] WiFi dropped mid-send, skipping");
        break;
      }

      HTTPClient http;
      String url = "http://" + String(SERVER_IP) + ":" + String(SERVER_PORT) + "/data";

      http.begin(url);
      http.addHeader("Content-Type", "application/json");
      http.setTimeout(3000);    // 3 s per attempt

      int code = http.POST(payload);
      http.end();

      if (code == 200) {
        Serial.println("[HTTP] ✅ Sent OK");
        sent = true;
      } else if (code > 0) {
        Serial.print("[HTTP] ❌ HTTP error: ");
        Serial.println(code);
      } else {
        Serial.print("[HTTP] ❌ Connection failed (attempt ");
        Serial.print(attempt);
        Serial.println("/3)");
        delay(300 * attempt);   // back-off: 300 ms, 600 ms, 900 ms
      }
    }

    if (!sent) {
      Serial.println("[HTTP] All attempts failed — will retry next second");
    }
  }

  delay(50);
}