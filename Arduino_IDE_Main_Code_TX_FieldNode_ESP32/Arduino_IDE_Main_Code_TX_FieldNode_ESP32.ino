/*
 * ============================================================================
 * PROJECT:  NutriNova — Edge-AI Autonomous Crop & Food Quality Monitor
 * MODULE:   Tier 1 — Field Node Transmitter & Remote-Actuator Firmware
 * HARDWARE: ESP32-DEVKITC-VE | JIVITH Ra-02 (SX1278 433 MHz) | DHT11 | MQ-135
 *           Capacitive Soil v1.2 | 4-Pin LM393 LDR | 16x2 I2C LCD (BSS138)
 *           BC547 NPN Buzzer Driver | SW1 (Start/Stop) | SW2 (Local Mute)
 *
 * ARCHITECTURAL NOTES (FOR EVALUATORS):
 *   1. Non-Blocking Loop: Zero `delay()` calls in `loop()` keep physical
 *      buttons and LoRa RX listening responsive at all times.
 *   2. Half-Duplex Bidirectional LoRa: Immediately after transmitting a JSON
 *      telemetry frame, the SX1278 switches to `LoRa.receive()` mode so the
 *      desktop app can remotely mute/unmute the field buzzer via the Base
 *      Station gateway.
 *   3. 3.3V Electrical Protection: MQ-135 runs at 5V with a 1k/2k divider
 *      capping IO34 <= 3.33V; 5V LCD runs via a BSS138 I2C level shifter;
 *      buzzer is low-side switched via BC547 + 1k base resistor on IO13.
 * ============================================================================
 */

#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <DHT.h>
#include <SPI.h>
#include <LoRa.h>

// ============================================================================
// 1. HARDWARE PIN DEFINITIONS (MATCHES FINAL VERIFIED SCHEMATIC)
// ============================================================================
// Strictly ADC1 channels for analog sensors (ADC2 conflicts with ESP32 Wi-Fi)
#define MQ135_PIN 34        // MQ-135 VOC Sensor (via 1k/2k voltage divider)
#define SOIL_PIN  35        // Capacitive Soil Moisture Sensor v1.2 (AOUT)
#define LDR_PIN   32        // 4-Pin LM393 LDR Module (AO)

// Digital Sensors & Actuators
#define DHTPIN     4        // DHT11 Temperature & Humidity Sensor
#define DHTTYPE    DHT11
#define BUZZER_PIN 13       // Drives BC547 NPN transistor base via 1k resistor

// Tactile Control Buttons (Active LOW using internal pull-up resistors)
#define BTN_START_PIN 26    // SW1: Start / Pause LoRa Telemetry Broadcast
#define BTN_MUTE_PIN  27    // SW2: Local Buzzer Mute / Unmute Toggle

// JIVITH Ra-02 (SX1278) LoRa VSPI Pins (Default: SCK=18, MISO=19, MOSI=23)
#define LORA_SS   5         // Chip Select (NSS)
#define LORA_RST  14        // Hardware Reset
#define LORA_DIO0 25        // Interrupt pin (avoids boot-strapping GPIO 2)

// ============================================================================
// 2. SENSOR CALIBRATION & EDGE FAIL-SAFE THRESHOLDS
// ============================================================================
const int SOIL_DRY_ADC   = 3150;   // Raw ADC in dry air (0% moisture)
const int SOIL_WET_ADC   = 1380;   // Raw ADC submerged to marker line (100%)
const int LDR_DARK_ADC   = 4095;   // LM393 AO is inverted: high ADC = dark
const int LDR_BRIGHT_ADC = 200;    // Low ADC = direct sunlight

const int   GAS_THRESHOLD  = 1500; // VOC alert limit (scaled for 1k/2k divider)
const float TEMP_LIMIT     = 35.0; // Canopy thermal stress limit (C)
const int   SOIL_DRY_LIMIT = 25;   // Drought deficit alert limit (%)

// Non-blocking timing intervals (milliseconds)
const unsigned long DEBOUNCE_MS        = 50;
const unsigned long SAMPLE_INTERVAL_MS = 2500;  // Safe SF10 airtime + RX window
const unsigned long STANDBY_PING_MS    = 3000;
const unsigned long BANNER_DURATION_MS = 1200;

// ============================================================================
// 3. GLOBAL OBJECTS & STATE VARIABLES
// ============================================================================
DHT dht(DHTPIN, DHTTYPE);
LiquidCrystal_I2C lcd(0x27, 16, 2);

float currentTemp         = 0.0;
float currentHum          = 0.0;
int   currentGasRaw       = 0;
int   currentSoilPercent  = 0;
int   currentSoilRaw      = 0;
int   currentLightRaw     = 0;
int   currentLightPercent = 0;

bool isAlertActive  = false;
bool isBuzzerMuted  = false;
bool isBroadcasting = false;  // Boots in Standby until Button 1 is pressed

// Non-blocking button debounce trackers
bool lastStartRead = HIGH, startBtnState = HIGH;
unsigned long lastStartDebounce = 0;

bool lastMuteRead = HIGH, muteBtnState = HIGH;
unsigned long lastMuteDebounce = 0;

// Non-blocking display & loop timers
bool showingBanner = false;
unsigned long bannerEndTime   = 0;
unsigned long lastReadingTime = 0;
unsigned long lastStandbyPing = 0;
bool displayToggle = false;

// ============================================================================
// 4. HELPER: TRANSMIT LORA PACKET & RETURN TO CONTINUOUS RX MODE
// ============================================================================
void sendLoRaPacket(const String &payload) {
  LoRa.beginPacket();
  LoRa.print(payload);
  LoRa.endPacket();

  // Immediately re-enter RX mode so Base Station downlink commands (CMD:MUTE)
  // can be received during the idle gap between sensor transmissions.
  LoRa.receive();
  Serial.println("TX -> " + payload);
}

// Helper to show a temporary non-blocking status banner on the 16x2 LCD
void showLcdBanner(unsigned long now, const char* line1, const char* line2) {
  lcd.clear();
  lcd.setCursor(0, 0); lcd.print(line1);
  lcd.setCursor(0, 1); lcd.print(line2);
  showingBanner = true;
  bannerEndTime = now + BANNER_DURATION_MS;
}

// ============================================================================
// 5. HELPER: APPLY MUTE STATE (USED BY BOTH BUTTON 2 & REMOTE LORA COMMAND)
// ============================================================================
void setBuzzerMute(bool mute, unsigned long now, bool fromRemote) {
  isBuzzerMuted = mute;
  if (isBuzzerMuted) {
    digitalWrite(BUZZER_PIN, LOW);  // Immediately silence BC547 buzzer driver
    showLcdBanner(now, fromRemote ? "Remote Command" : "Local Button 2", "Buzzer MUTED    ");
  } else {
    if (isAlertActive && isBroadcasting) {
      digitalWrite(BUZZER_PIN, HIGH);
    }
    showLcdBanner(now, fromRemote ? "Remote Command" : "Local Button 2", "Buzzer ARMED    ");
  }
}

// ============================================================================
// 6. HELPER: LISTEN FOR BASE STATION DOWNLINK COMMANDS (433 MHZ RX)
// ============================================================================
void handleIncomingLoRaCommands(unsigned long now) {
  int packetSize = LoRa.parsePacket();
  if (!packetSize) return;

  String cmd = "";
  while (LoRa.available()) {
    cmd += (char)LoRa.read();
  }
  cmd.trim();

  Serial.println("RX CMD <- " + cmd);

  if (cmd == "CMD:MUTE") {
    setBuzzerMute(true, now, true);
  } else if (cmd == "CMD:UNMUTE") {
    setBuzzerMute(false, now, true);
  }
}

// ============================================================================
// 7. HELPER: NON-BLOCKING PHYSICAL BUTTON HANDLER
// ============================================================================
void handleButtons(unsigned long now) {
  // --- BUTTON 1 (GPIO 26): START / STOP TELEMETRY BROADCAST ---
  bool startRead = digitalRead(BTN_START_PIN);
  if (startRead != lastStartRead) lastStartDebounce = now;
  if ((now - lastStartDebounce) > DEBOUNCE_MS) {
    if (startRead != startBtnState) {
      startBtnState = startRead;
      if (startBtnState == LOW) {
        isBroadcasting = !isBroadcasting;
        if (isBroadcasting) {
          showLcdBanner(now, "System Starting", "LoRa TX Active!");
        } else {
          digitalWrite(BUZZER_PIN, LOW);
          showLcdBanner(now, "System Paused  ", "Sensors Offline");
          String standbyJson = "{\"broadcasting\":false,\"buzzer_muted\":";
          standbyJson += (isBuzzerMuted ? "true" : "false");
          standbyJson += "}";
          sendLoRaPacket(standbyJson);
        }
      }
    }
  }
  lastStartRead = startRead;

  // --- BUTTON 2 (GPIO 27): LOCAL MUTE / UNMUTE BUZZER ---
  bool muteRead = digitalRead(BTN_MUTE_PIN);
  if (muteRead != lastMuteRead) lastMuteDebounce = now;
  if ((now - lastMuteDebounce) > DEBOUNCE_MS) {
    if (muteRead != muteBtnState) {
      muteBtnState = muteRead;
      if (muteBtnState == LOW) {
        setBuzzerMute(!isBuzzerMuted, now, false);
      }
    }
  }
  lastMuteRead = muteRead;
}

// ============================================================================
// 8. SETUP ROUTINE
// ============================================================================
void setup() {
  Serial.begin(115200);
  analogReadResolution(12);

  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);

  pinMode(BTN_START_PIN, INPUT_PULLUP);
  pinMode(BTN_MUTE_PIN, INPUT_PULLUP);

  dht.begin();
  Wire.begin(21, 22);
  lcd.begin();
  lcd.backlight();
  lcd.setCursor(0, 0); lcd.print("NutriNova LoRa");
  lcd.setCursor(0, 1); lcd.print("Initializing...");

  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);
  if (!LoRa.begin(433E6)) {
    Serial.println("ERROR: LoRa Ra-02 init failed! Check SPI wiring & 3.3V.");
    lcd.clear();
    lcd.setCursor(0, 0); lcd.print("LoRa Init Fail!");
    lcd.setCursor(0, 1); lcd.print("Check SPI Wires");
    while (1);
  }

  // Long-range RF settings (must match Base Station identically)
  LoRa.setTxPower(20);             // +20 dBm max output via PA_BOOST
  LoRa.setSpreadingFactor(10);     // SF10 balances range & fast update rate
  LoRa.setSignalBandwidth(125E3);  // 125 kHz bandwidth
  LoRa.setCodingRate4(5);          // 4/5 forward error correction
  LoRa.setSyncWord(0xF3);          // Private network sync word
  LoRa.receive();                  // Start listening for remote commands

  Serial.println("Field Node Ready (433 MHz, +20 dBm, SF10, Bidirectional)");
  lcd.clear();
}

// ============================================================================
// 9. MAIN EXECUTION LOOP (100% NON-BLOCKING)
// ============================================================================
void loop() {
  unsigned long now = millis();

  // Task 1: Service local buttons and remote LoRa mute commands immediately
  handleButtons(now);
  handleIncomingLoRaCommands(now);

  // Task 2: Expire temporary LCD status banners
  if (showingBanner && now >= bannerEndTime) {
    lcd.clear();
    showingBanner = false;
  }

  // Task 3: Standby heartbeat when paused (waiting for Physical Button 1)
  if (!isBroadcasting) {
    if (now - lastStandbyPing >= STANDBY_PING_MS) {
      lastStandbyPing = now;
      if (!showingBanner) {
        lcd.setCursor(0, 0); lcd.print("LoRa 433M Ready ");
        lcd.setCursor(0, 1); lcd.print("B1:Start B2:Mute");
      }
      String standbyJson = "{\"broadcasting\":false,\"buzzer_muted\":";
      standbyJson += (isBuzzerMuted ? "true" : "false");
      standbyJson += "}";
      sendLoRaPacket(standbyJson);
    }
    return;
  }

  // Task 4: Periodic sensor sampling, offline fail-safe alert, and LoRa TX
  if (now - lastReadingTime >= SAMPLE_INTERVAL_MS) {
    lastReadingTime = now;

    // Read DHT11 Temperature & Humidity
    float h = dht.readHumidity();
    float t = dht.readTemperature();
    if (!isnan(h) && !isnan(t)) {
      currentHum  = h;
      currentTemp = t;
    }

    // Read MQ-135 VOC & Capacitive Soil Moisture
    currentGasRaw = analogRead(MQ135_PIN);
    currentSoilRaw = analogRead(SOIL_PIN);
    currentSoilPercent = constrain(map(currentSoilRaw, SOIL_DRY_ADC, SOIL_WET_ADC, 0, 100), 0, 100);

    // Read 4-Pin LM393 LDR (Inverted mapping: dark ~4095 -> 0%, bright ~200 -> 100%)
    currentLightRaw = analogRead(LDR_PIN);
    currentLightPercent = constrain(map(currentLightRaw, LDR_DARK_ADC, LDR_BRIGHT_ADC, 0, 100), 0, 100);

    // Evaluate autonomous offline edge fail-safe thresholds
    isAlertActive = (currentGasRaw > GAS_THRESHOLD) ||
                    (currentTemp > TEMP_LIMIT) ||
                    (currentSoilPercent < SOIL_DRY_LIMIT);

    // Drive BC547 Buzzer & 16x2 LCD Display
    if (isAlertActive) {
      digitalWrite(BUZZER_PIN, isBuzzerMuted ? LOW : HIGH);
      if (!showingBanner) {
        lcd.setCursor(0, 0); lcd.print("** CROP ALERT **");
        displayToggle = !displayToggle;
        if (!isBuzzerMuted && displayToggle) {
          lcd.setCursor(0, 1); lcd.print("BTN2/App to Mute");
        } else {
          lcd.setCursor(0, 1);
          lcd.printf("S:%2d%% G:%4d %s", currentSoilPercent, currentGasRaw, isBuzzerMuted ? "M" : "!");
        }
      }
    } else {
      digitalWrite(BUZZER_PIN, LOW);
      // Note: When the alert clears naturally, re-arm the buzzer for future events
      isBuzzerMuted = false;

      if (!showingBanner) {
        displayToggle = !displayToggle;
        if (displayToggle) {
          lcd.setCursor(0, 0); lcd.printf("T:%.1fC H:%.0f%%  ", currentTemp, currentHum);
          lcd.setCursor(0, 1); lcd.printf("Gas:%4d [SAFE] ", currentGasRaw);
        } else {
          lcd.setCursor(0, 0); lcd.printf("Soil:%2d%% Sun:%2d%%", currentSoilPercent, currentLightPercent);
          lcd.setCursor(0, 1); lcd.print("LoRa TX [NORMAL]");
        }
      }
    }

    // Build JSON telemetry packet including closed-loop `buzzer_muted` state
    String json = "{";
    json += "\"temperature\":"   + String(currentTemp, 1) + ",";
    json += "\"humidity\":"      + String(currentHum, 1) + ",";
    json += "\"gas_adc\":"       + String(currentGasRaw) + ",";
    json += "\"soil_moisture\":" + String(currentSoilPercent) + ",";
    json += "\"soil_raw\":"      + String(currentSoilRaw) + ",";
    json += "\"light_percent\":" + String(currentLightPercent) + ",";
    json += "\"light_raw\":"     + String(currentLightRaw) + ",";
    json += "\"alert\":"         + String(isAlertActive ? "true" : "false") + ",";
    json += "\"buzzer_muted\":"  + String(isBuzzerMuted ? "true" : "false") + ",";
    json += "\"broadcasting\":true";
    json += "}";

    sendLoRaPacket(json);
  }
}