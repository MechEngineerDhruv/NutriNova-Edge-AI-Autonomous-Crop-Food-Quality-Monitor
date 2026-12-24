# NutriNova — Edge-AI Autonomous Crop & Food Quality Monitor

NutriNova is a three-tier Edge-AI IoT monitoring system built for real-time crop microclimate telemetry, post-harvest spoilage detection, remote buzzer actuation, and hybrid cloud/offline pest and disease triage.

Developed under **ASIP-101 Food and Nutrition 2** at the Department of Mechanical Engineering, Atria Institute of Technology.

---

## System Architecture

```text
┌──────────────────────────────┐        433 MHz LoRa (Bidirectional)        ┌───────────────────────────────┐
│      Tier 1: Field Node      │ ─────────────────────────────────────────► │    Tier 2: Base Station       │
│  ESP32-DEVKITC-VE + Ra-02    │ ◄───────────────────────────────────────── │  ESP32 DEVKIT V1 DOIT + Ra-02 │
│  DHT11 | MQ-135 | Soil v1.2  │         Telemetry JSON / CMD:MUTE          │  HTTP /api/data & /api/mute   │
│  LM393 | 16x2 LCD | Buzzer   │                                            │  HW Wi-Fi Mode Button (D26)   │
└──────────────────────────────┘                                            └──────────────┬────────────────┘
                                                                                           │ Local Wi-Fi (STA / SoftAP)
                                                                                           ▼
                                                                            ┌───────────────────────────────┐
                                                                            │  Tier 3: Windows Desktop Hub  │
                                                                            │  NiceGUI (Vue/Quasar) + SQLite│
                                                                            │  Random Forest | Gemini Vision│
                                                                            │  Offline CV | Crop Planner    │
                                                                            └───────────────────────────────┘
```

### Key Features
* **Bidirectional 433 MHz LoRa Link:** JIVITH Ra-02 (SX1278) transceivers configured at `+20 dBm`, `SF10`, `125 kHz`, `CR 4/5`, and SyncWord `0xF3` for long-range telemetry and closed-loop remote buzzer muting (`CMD:MUTE` / `CMD:UNMUTE`).
* **Dual-Mode Wi-Fi Gateway with Hardware Toggle:** Physical push button (`SW3` on `GPIO 26`) switches the Base Station live between **Router/Hotspot (`STA`)** mode and **Standalone SoftAP (`NutriNova-Gateway`, `192.168.4.1`)** mode, persisted across reboots in ESP32 NVS flash.
* **Event-Driven Desktop Control Hub (v4.0):** Built in Python 3.10 (`Main_Code.py`) with NiceGUI (FastAPI + Vue/Quasar WebSockets) and Edge WebView2 (`pywebview`) for flicker-free live telemetry updates across four tabs:
  1. **Live Telemetry:** 8 KPI cards, 3 crop-synced Plotly radial gauges, dual-axis SQLite trendline, CSV export, and a dedicated **Remote Mute Field Buzzer** button.
  2. **Pest & Disease Triage:** Leaf/produce image upload using **Hybrid Gemini Vision API** with automatic **Offline Pillow/NumPy CV fallback**, paired with 4 real-time epidemiological disease-risk meters and Open-Meteo regional weather forecasts.
  3. **Input & Crop Planner:** Persistent sowing-date tracker (Days After Sowing & growth stage), stage-based NPK fertilizer checklist with live sensor guardrails, and 0–100% multi-crop suitability scoring.
  4. **Gemini API Hub:** Local SQLite API key vault, model switcher, **Force Offline Fallback** demo toggle, connection ping test, and live telemetry-aware Agronomist Q&A.
* **Offline-First Agronomic Intelligence:** Local SQLite persistence (`nutrinova_lora.db`), Tetens Vapor Pressure Deficit (VPD) physics calculation, light-aware thermal diagnostics (`Solar Heat Scorch` vs. `Enclosed Thermal Buildup`), a 5-feature `scikit-learn` Random Forest stress classifier, and optional rate-limited Telegram alerts.

---

## Repository Structure

```text
nutri-nova/
├── Arduino_IDE_Main_Code_RX_BaseStation_WiFi_Gateway_ESP32/  # Tier 2: Base Station LoRa-to-Wi-Fi Gateway (.ino)
├── Arduino_IDE_Main_Code_TX_FieldNode_ESP32/                 # Tier 1: Field Node TX + Remote Mute RX (.ino)
├── Python_Old_Versions/                                      # Archived prototypes (v1.0–v3.0)
├── Schematics/                                               # Supporting EasyEDA exports & subsystem diagrams
├── Main Schematic.png                                        # Full EasyEDA System Schematic (Field Node + Base Station)
├── Main_Code.py                                              # Tier 3: NiceGUI v4.0 Standalone Desktop Hub
├── .gitignore
└── README.md
```

---

## Hardware Architecture & Schematic

![NutriNova Main Schematic](Main%20Schematic.png)

### Protection & Power Stability
* **I2C Level Shifting:** 4-channel bidirectional `BSS138` level shifter isolates the 5V 16x2 I2C LCD pull-ups from ESP32 `IO21`/`IO22` (`3.3V`).
* **ADC Input Protection:** `MQ-135` heater runs on `+5V` while a `1 kΩ / 2 kΩ` resistor voltage divider caps the `AO` output to `≤ 3.33V` at `IO34`.
* **Low-Side Buzzer Driver:** 5V active buzzer is switched via a `BC547` NPN transistor with a `1 kΩ` base resistor on `IO13` (~2.6 mA GPIO draw).
* **RF Rail Decoupling:** Each Ra-02 module has `100 µF` electrolytic and `0.1 µF` ceramic capacitors in parallel across `3.3V` and `GND` to prevent TX/Wi-Fi brownouts.

### Field Node Pin Mapping (`ESP32-DEVKITC-VE`)

| Module / Component | Module Pin | ESP32 Pin | Notes |
| :--- | :--- | :--- | :--- |
| **SX1278 Ra-02 (433 MHz)** | `NSS` / `SCK` / `MISO` / `MOSI` | `IO5` / `IO18` / `IO19` / `IO23` | VSPI bus; attach 433 MHz antenna before power-on |
| **SX1278 Ra-02 (433 MHz)** | `RESET` / `DIO0` | `IO14` / `IO25` | `DIO0` avoids boot-strapping GPIO 2 |
| **DHT11** | `SIGNAL` | `IO4` | `3.3V` supply |
| **MQ-135 Gas Sensor** | `AO` (via `1 kΩ / 2 kΩ` divider) | `IO34` (ADC1) | `VCC` on `+5V`; midpoint tapped to `IO34` |
| **Capacitive Soil v1.2** | `AOUT` | `IO35` (ADC1) | `3.3V` supply; keep top electronics dry |
| **4-Pin LM393 LDR** | `AO` | `IO32` (ADC1) | Inverted analog mapping (`3.3V` supply) |
| **16x2 I2C LCD (via BSS138)** | `SDA` / `SCL` (`LV2` / `LV1`) | `IO21` / `IO22` | `LV = 3.3V`, `HV = +5V`, Address `0x27` |
| **5V Active Buzzer (`BC547`)** | Base via `1 kΩ` (`R3`) | `IO13` | Collector → `Buzzer -`, Emitter → `GND` |
| **Start/Stop Button (`SW1`)** | Diagonal pins | `IO26` ↔ `GND` | `INPUT_PULLUP` |
| **Local Mute Button (`SW2`)** | Diagonal pins | `IO27` ↔ `GND` | `INPUT_PULLUP` |

### Base Station Pin Mapping (`ESP32 DEVKIT V1 DOIT`)

| Module / Component | Module Pin | ESP32 Pin | Notes |
| :--- | :--- | :--- | :--- |
| **SX1278 Ra-02 (433 MHz)** | `NSS` / `SCK` / `MISO` / `MOSI` | `D5` / `D18` / `D19` / `D23` | `3.3V` + `100 µF` & `0.1 µF` decoupling |
| **SX1278 Ra-02 (433 MHz)** | `RESET` / `DIO0` | `D14` / `D25` | All 4 Ra-02 `GND` pins grounded |
| **Wi-Fi Mode Button (`SW3`)** | Diagonal pins | `D26` ↔ `GND` | Toggles `STA` ↔ `SoftAP` live |
| **Mode Status LED (`LED1`)** | Anode via `220 Ω` (`R4`) | `D27` → `GND` | `ON` = SoftAP, `OFF` = Router/Hotspot |

---

## Optimal Field Sensor Placement

| Vertical Zone | Component | Placement Guideline |
| :--- | :--- | :--- |
| **Sky & RF Zone** (120 cm+) | 433 MHz LoRa Antenna & LM393 LDR | Mount antenna strictly vertical above foliage; angle LDR toward open sky with no shadows. |
| **Crop Canopy Zone** (30–90 cm) | ESP32 Enclosure, DHT11, MQ-135 | Keep DHT11 shaded inside a ventilated cover at leaf height; mount MQ-135 lower (15–30 cm) and at least 15 cm away from the DHT11 heater. |
| **Soil Root Zone** (0 cm) | Capacitive Soil Sensor v1.2 | Insert vertically 5–10 cm from stem only up to the white marker line; seal/keep top PCB dry. |

---

## Getting Started

### 1. Flash ESP32 Firmware (Arduino IDE)
Install these libraries via the Arduino Library Manager:
* `LoRa` by Sandeep Mistry
* `DHT sensor library` by Adafruit
* `LiquidCrystal_I2C`

Steps:
1. Open the sketch inside `Arduino_IDE_Main_Code_RX_BaseStation_WiFi_Gateway_ESP32/` and update `STA_SSID` and `STA_PASS` with your 2.4 GHz Wi-Fi or phone hotspot credentials.
2. Confirm both 433 MHz uFL antennas are connected before powering on either board.
3. Flash `Arduino_IDE_Main_Code_TX_FieldNode_ESP32/` to the Field Node and `Arduino_IDE_Main_Code_RX_BaseStation_WiFi_Gateway_ESP32/` to the Base Station (`115200` baud).

### 2. Install Python Dependencies
Requires **Python 3.10+** and **Microsoft Edge WebView2 Runtime** (pre-installed on Windows 10/11).

```powershell
git clone [https://github.com/MechEngineerDhruv/nutri-nova.git](https://github.com/MechEngineerDhruv/nutri-nova.git)
cd nutri-nova
python -m venv venv
.\venv\Scripts\activate
pip install nicegui pywebview httpx plotly pandas scikit-learn "numpy<2" pillow
```

### 3. Run the Desktop Hub

```powershell
python Main_Code.py
```

1. Enter your Base Station IP (`192.168.4.1` in SoftAP mode, or `nutrinova-gw.local` / router IP in STA mode) and click **Start Link**.
2. Press **Button 1 (`SW1`)** on the Field Node to start live 433 MHz telemetry transmission.
3. *(Optional)* Open the **Gemini API Hub** tab to enter a Google AI Studio API key for Gemini Vision leaf screening and telemetry-aware Q&A. Leave blank or enable **Force Offline Fallback** to run 100% offline.

---

## Security & Repo Notes
* `nutrinova_lora.db` stores telemetry logs and your local Gemini API key—it is excluded via `.gitignore` and should never be committed.
* Replace real Wi-Fi SSID/password values in `Arduino_IDE_Main_Code_RX_BaseStation_WiFi_Gateway_ESP32/` with placeholders before pushing to a public repository.

---

## Revision History
* **v1.0:** Single-ESP32 Wi-Fi prototype with Streamlit dashboard, Tetens VPD, Random Forest classifier, SQLite logging, and Telegram alerts.
* **v2.0 / v2.1:** Added 4-pin LM393 light-aware thermal rules, dual-ESP32 433 MHz LoRa link, non-blocking `millis()` buttons, and `DIO0` moved to `GPIO 25`.
* **v3.0:** Upgraded to async Wi-Fi HTTP gateway polling and migrated UI to event-driven NiceGUI + Edge WebView2 desktop window.
* **v4.0:** Added bidirectional remote buzzer muting (`/api/mute`), Base Station hardware Wi-Fi mode switch (`GPIO 26`), Hybrid Gemini Vision + Offline CV leaf triage, Input & Crop Planner, and dedicated Gemini API Hub tab.

---

## Author
**Dhruv U P** (`1AT24ME008`) — Department of Mechanical Engineering, Atria Institute of Technology, Bengaluru.