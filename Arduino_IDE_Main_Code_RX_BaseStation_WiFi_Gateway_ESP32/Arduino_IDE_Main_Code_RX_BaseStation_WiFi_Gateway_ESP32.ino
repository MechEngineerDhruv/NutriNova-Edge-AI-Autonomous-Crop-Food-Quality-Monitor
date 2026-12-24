/*
 * ============================================================================
 * PROJECT:  NutriNova — Edge-AI Autonomous Crop & Food Quality Monitor
 * MODULE:   Tier 2 — Bidirectional LoRa-to-Wi-Fi Gateway (Base Station)
 * HARDWARE: ESP32 DEVKIT V1 DOIT | JIVITH Ra-02 (SX1278 433 MHz, SPI)
 *           Physical Wi-Fi Mode Button (SW_MODE on GPIO 26 -> GND)
 *           Optional Mode LED (GPIO 27 -> 220 Ohm -> LED -> GND)
 *
 * ARCHITECTURAL NOTES (FOR EVALUATORS):
 *   1. Dual-Mode Wi-Fi with Hardware Toggle:
 *      Pressing SW_MODE (GPIO 26) switches live between Station Mode (STA:
 *      joins router/phone hotspot for internet + Gemini Vision) and SoftAP
 *      Mode ("NutriNova-Gateway", 192.168.4.1 for 100% offline rural demos).
 *      The selected mode is persisted in ESP32 NVS (`Preferences`).
 *   2. Collision-Free Remote Buzzer Mute (Half-Duplex Downlink):
 *      HTTP requests to `/api/mute?state=1` (or `0`) queue a LoRa command.
 *      60 ms after receiving a Field Node packet—right as the Field Node opens
 *      its RX window—the gateway transmits `CMD:MUTE`/`CMD:UNMUTE` and repeats
 *      for up to 4 windows until Field Node JSON confirms the new mute state.
 * ============================================================================
 */

#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <SPI.h>
#include <LoRa.h>

// ============================================================================
// 1. WI-FI CREDENTIALS & DEFAULTS
// ============================================================================
// Station Mode (Router or 2.4 GHz Smartphone Hotspot — enables Internet/Gemini)
const char* STA_SSID = "WIFI_SSID";
const char* STA_PASS = "WIFI_PASSWORD";

// SoftAP Mode (Standalone Offline Hotspot created by the Base Station itself)
const char* AP_SSID  = "NutriNova-Gateway";
const char* AP_PASS  = "nutrinova123";        // Must be >= 8 characters
const char* MDNS_NAME = "nutrinova-gw";       // Reachable at http://nutrinova-gw.local

// ============================================================================
// 2. PIN DEFINITIONS (MATCHES BASE STATION SCHEMATIC + NEW MODE BUTTON)
// ============================================================================
// JIVITH Ra-02 (SX1278) VSPI Pins (Default: SCK=18, MISO=19, MOSI=23)
#define LORA_SS   5
#define LORA_RST  14
#define LORA_DIO0 25          // Avoids boot-strapping pin GPIO 2

// Physical Wi-Fi Mode Toggle Button & Optional Indicator LED
#define BTN_WIFI_MODE_PIN 26  // Tactile switch wired between GPIO 26 and GND
#define LED_WIFI_MODE_PIN 27  // Optional LED: HIGH = SoftAP, LOW = Router/Hotspot

// ============================================================================
// 3. GLOBAL GATEWAY STATE
// ============================================================================
WebServer server(80);
Preferences prefs;

bool useSoftAP = false;        // Loaded from NVS on boot; toggled via GPIO 26

// Latest Field Node Telemetry Cache
String latestLoRaBody  = "";
bool   hasReceivedPacket = false;
unsigned long packetId   = 0;
int    latestRssi        = -120;
unsigned long lastPacketMs = 0;

// Closed-Loop Remote Buzzer Mute Downlink Queue
String        pendingLoRaCmd    = "";     // "CMD:MUTE" or "CMD:UNMUTE"
bool          desiredMuteState  = false;
int           pendingRetries    = 0;      // Retries across RX windows until confirmed
bool          txScheduled       = false;
unsigned long txDueMs           = 0;      // 60 ms post-RX turn-around timer

// Non-blocking Button Debounce & Wi-Fi Watchdog Timers
bool lastModeBtnRead = HIGH, modeBtnState = HIGH;
unsigned long lastModeDebounce = 0;
const unsigned long DEBOUNCE_MS = 50;

unsigned long lastWifiCheckMs = 0;
const unsigned long WIFI_RETRY_MS = 10000;

// ============================================================================
// 4. WI-FI MODE SWITCHER (STA <-> SOFTAP WITH NVS PERSISTENCE)
// ============================================================================
void startWiFiMode(bool apMode) {
  useSoftAP = apMode;
  digitalWrite(LED_WIFI_MODE_PIN, useSoftAP ? HIGH : LOW);

  // Cleanly tear down previous Wi-Fi mode before switching
  MDNS.end();
  WiFi.disconnect(true);
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_OFF);
  delay(100);  // Brief radio settle during explicit mode transition only

  if (useSoftAP) {
    WiFi.mode(WIFI_AP);
    WiFi.softAP(AP_SSID, AP_PASS);
    Serial.println("--------------------------------------------------");
    Serial.printf("MODE: SoftAP Active | SSID: %s | PASS: %s\n", AP_SSID, AP_PASS);
    Serial.print("Base Station IP: "); Serial.println(WiFi.softAPIP());
    Serial.println("--------------------------------------------------");
  } else {
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);  // Disable modem sleep for snappy HTTP responses
    WiFi.begin(STA_SSID, STA_PASS);
    Serial.println("--------------------------------------------------");
    Serial.printf("MODE: Router/Hotspot (STA) | Connecting to %s", STA_SSID);

    unsigned long t0 = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - t0 < 12000) {
      delay(250);
      Serial.print(".");
    }
    Serial.println();

    if (WiFi.status() == WL_CONNECTED) {
      Serial.print("STA Connected | Base Station IP: ");
      Serial.println(WiFi.localIP());
    } else {
      Serial.println("STA not connected yet; watchdog will keep retrying.");
    }
    Serial.println("--------------------------------------------------");
  }

  if (MDNS.begin(MDNS_NAME)) {
    MDNS.addService("http", "tcp", 80);
    Serial.printf("mDNS Ready -> http://%s.local/api/data\n", MDNS_NAME);
  }
}

void handleModeButton(unsigned long now) {
  bool reading = digitalRead(BTN_WIFI_MODE_PIN);
  if (reading != lastModeBtnRead) lastModeDebounce = now;
  if ((now - lastModeDebounce) > DEBOUNCE_MS) {
    if (reading != modeBtnState) {
      modeBtnState = reading;
      if (modeBtnState == LOW) {
        bool nextMode = !useSoftAP;
        // Persist chosen mode so rebooting keeps the same Wi-Fi mode
        prefs.begin("nutrinova", false);
        prefs.putBool("softap", nextMode);
        prefs.end();

        Serial.printf("Physical Mode Button Pressed -> Switching to %s\n",
                      nextMode ? "SoftAP" : "Router/Hotspot (STA)");
        startWiFiMode(nextMode);
      }
    }
  }
  lastModeBtnRead = reading;
}

// ============================================================================
// 5. LORA DOWNLINK TRANSMITTER (NON-BLOCKING)
// ============================================================================
void sendDownlinkNow() {
  if (pendingLoRaCmd.length() == 0) return;

  LoRa.beginPacket();
  LoRa.print(pendingLoRaCmd);
  LoRa.endPacket();
  LoRa.receive();  // Immediately resume listening for Field Node telemetry

  Serial.printf("DOWNLINK TX -> %s (retries left: %d)\n",
                pendingLoRaCmd.c_str(), pendingRetries - 1);
  if (pendingRetries > 0) pendingRetries--;
  if (pendingRetries == 0) pendingLoRaCmd = "";
}

// ============================================================================
// 6. HTTP REST API ENDPOINTS (SERVED TO NICEGUI DESKTOP APP)
// ============================================================================
void sendCorsHeaders() {
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.sendHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
  server.sendHeader("Cache-Control", "no-store");
}

void handleApiData() {
  sendCorsHeaders();
  String activeIp = useSoftAP ? WiFi.softAPIP().toString() : WiFi.localIP().toString();
  String modeStr  = useSoftAP ? "AP" : "STA";

  if (!hasReceivedPacket) {
    String emptyJson = "{";
    emptyJson += "\"gateway_online\":true,";
    emptyJson += "\"has_packet\":false,";
    emptyJson += "\"packet_id\":0,";
    emptyJson += "\"wifi_mode\":\"" + modeStr + "\",";
    emptyJson += "\"wifi_ip\":\"" + activeIp + "\",";
    emptyJson += "\"mute_pending\":" + String(pendingRetries > 0 ? "true" : "false") + ",";
    emptyJson += "\"uptime_ms\":" + String(millis());
    emptyJson += "}";
    server.send(200, "application/json", emptyJson);
    return;
  }

  unsigned long ageMs = millis() - lastPacketMs;
  String response = latestLoRaBody;
  response += ",\"gateway_online\":true";
  response += ",\"has_packet\":true";
  response += ",\"packet_id\":"    + String(packetId);
  response += ",\"rssi\":"         + String(latestRssi);
  response += ",\"age_ms\":"       + String(ageMs);
  response += ",\"wifi_mode\":\""  + modeStr + "\"";
  response += ",\"wifi_ip\":\""    + activeIp + "\"";
  response += ",\"mute_pending\":" + String(pendingRetries > 0 ? "true" : "false");
  response += "}";

  server.send(200, "application/json", response);
}

// Remote Mute Endpoint: POST or GET `/api/mute?state=1` (mute) or `state=0` (unmute)
void handleApiMute() {
  sendCorsHeaders();
  if (server.method() == HTTP_OPTIONS) {
    server.send(204);
    return;
  }

  bool muteReq = true;
  if (server.hasArg("state")) {
    String s = server.arg("state");
    muteReq = (s == "1" || s == "true");
  }

  desiredMuteState = muteReq;
  pendingLoRaCmd   = muteReq ? "CMD:MUTE" : "CMD:UNMUTE";
  pendingRetries   = 4;  // Transmit immediately + confirm over next RX windows

  // Fire one immediate downlink right away (catches Field Node if currently idle/listening)
  sendDownlinkNow();

  String resp = "{\"queued\":true,\"command\":\"" + String(muteReq ? "CMD:MUTE" : "CMD:UNMUTE") + "\"}";
  server.send(200, "application/json", resp);
}

void handleRoot() {
  server.send(200, "text/plain",
              "NutriNova LoRa-to-WiFi Gateway v4.0 | Telemetry: /api/data | Remote Mute: /api/mute?state=1");
}

// ============================================================================
// 7. SETUP ROUTINE
// ============================================================================
void setup() {
  Serial.begin(115200);

  pinMode(BTN_WIFI_MODE_PIN, INPUT_PULLUP);
  pinMode(LED_WIFI_MODE_PIN, OUTPUT);

  // Initialize JIVITH Ra-02 (SX1278) at 433 MHz
  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);
  if (!LoRa.begin(433E6)) {
    Serial.println("ERROR: LoRa Base Station Init Failed! Check SPI wiring & 3.3V.");
    while (1);
  }

  // RF tuning must match Field Node identically
  LoRa.setTxPower(20);             // +20 dBm so remote mute reaches full Field Node range
  LoRa.setSpreadingFactor(10);
  LoRa.setSignalBandwidth(125E3);
  LoRa.setCodingRate4(5);
  LoRa.setSyncWord(0xF3);
  LoRa.receive();

  // Restore last saved Wi-Fi mode from NVS flash (defaults to STA / Router mode)
  prefs.begin("nutrinova", true);
  bool savedSoftAP = prefs.getBool("softap", false);
  prefs.end();

  startWiFiMode(savedSoftAP);

  // Register HTTP endpoints
  server.on("/", HTTP_GET, handleRoot);
  server.on("/api/data", HTTP_GET, handleApiData);
  server.on("/api/mute", HTTP_ANY, handleApiMute);
  server.begin();
  Serial.println("HTTP Gateway v4.0 Ready (Port 80). Press GPIO 26 button to switch STA <-> SoftAP.");
}

// ============================================================================
// 8. MAIN NON-BLOCKING GATEWAY LOOP
// ============================================================================
void loop() {
  unsigned long now = millis();

  // Task 1: Service physical Wi-Fi Mode toggle button and HTTP clients
  handleModeButton(now);
  server.handleClient();

  // Task 2: Fire scheduled collision-free LoRa downlink after 60 ms turn-around
  if (txScheduled && now >= txDueMs) {
    txScheduled = false;
    sendDownlinkNow();
  }

  // Task 3: Poll SX1278 FIFO for incoming Field Node telemetry packets
  int packetSize = LoRa.parsePacket();
  if (packetSize) {
    String incoming = "";
    while (LoRa.available()) {
      incoming += (char)LoRa.read();
    }
    incoming.trim();

    if (incoming.startsWith("{") && incoming.endsWith("}")) {
      // Closed-loop confirmation: stop retrying once Field Node reports matching mute state
      if (pendingRetries > 0) {
        String expectedToken = desiredMuteState ? "\"buzzer_muted\":true" : "\"buzzer_muted\":false";
        if (incoming.indexOf(expectedToken) != -1) {
          pendingRetries = 0;
          pendingLoRaCmd = "";
          txScheduled    = false;
          Serial.println("ACK: Field Node confirmed remote buzzer state!");
        } else {
          // Schedule downlink 60 ms after RX so Field Node is cleanly in LoRa.receive()
          txScheduled = true;
          txDueMs     = now + 60;
        }
      }

      incoming.remove(incoming.length() - 1);  // Strip '}' for fast metadata merge
      latestLoRaBody    = incoming;
      latestRssi        = LoRa.packetRssi();
      lastPacketMs      = now;
      packetId++;
      hasReceivedPacket = true;

      Serial.printf("[PKT #%lu | RSSI %d dBm] %s}\n", packetId, latestRssi, latestLoRaBody.c_str());
    }
  }

  // Task 4: Non-blocking STA Wi-Fi reconnect watchdog
  if (!useSoftAP && WiFi.status() != WL_CONNECTED && (now - lastWifiCheckMs >= WIFI_RETRY_MS)) {
    lastWifiCheckMs = now;
    Serial.println("STA Wi-Fi dropped; retrying in background...");
    WiFi.reconnect();
  }
}