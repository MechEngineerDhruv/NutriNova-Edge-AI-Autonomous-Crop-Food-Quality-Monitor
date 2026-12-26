<h1 align="center">NutriNova — Edge-AI Autonomous Crop & Food Quality Monitor</h1>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/UI-NiceGUI%20%2F%20WebView2-10b981" alt="NiceGUI" />
  <img src="https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite3-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Edge-Dual%20ESP32%20%2B%20433MHz%20LoRa-E7352C?logo=espressif&logoColor=white" alt="ESP32" />
  <br>
  <img src="https://img.shields.io/badge/Telemetry-Plotly%20Gauges%20%2F%20Trends-3F4F75?logo=plotly&logoColor=white" alt="Plotly" />
  <img src="https://img.shields.io/badge/ML-Random%20Forest-F7931E?logo=scikitlearn&logoColor=white" alt="Scikit-Learn" />
  <img src="https://img.shields.io/badge/Vision-Gemini%20API%20%2F%20Offline%20CV-8E75B2?logo=googlegemini&logoColor=white" alt="Gemini Vision" />
</p>

<!-- 
<p align="center">
  <img src="images/screenshot1.png" width="900" alt="Real Field Node Hardware">
</p>

<p align="center">
  <img src="images/screenshot2.png" width="900" alt="Real Base Station Hardware">
</p>
-->

NutriNova is an offline-first, three-tier Edge-AI IoT monitoring platform built for real-time crop microclimate telemetry, post-harvest spoilage detection, closed-loop remote buzzer actuation, and hybrid cloud/offline pest and disease triage.

Developed under **ASIP-101 Food and Nutrition** at Atria Institute of Technology.

---

## Table of Contents

1. [Problem Statement & Design Philosophy](#problem-statement--design-philosophy)
2. [System Architecture](#system-architecture)
3. [RF Link, Telemetry Protocol & Gateway REST API](#rf-link-telemetry-protocol--gateway-rest-api)
4. [Hardware Architecture, BOM & Pin Mapping](#hardware-architecture-bom--pin-mapping)
5. [Sensor Calibration & Optimal Field Placement](#sensor-calibration--optimal-field-placement)
6. [Agronomic Physics, Edge-AI & Hybrid Vision Engine](#agronomic-physics-edge-ai--hybrid-vision-engine)
7. [Desktop Control Hub (v4.0) & SQLite Schema](#desktop-control-hub-v40--sqlite-schema)
8. [Repository Structure](#repository-structure)
9. [Getting Started & Demo Verification](#getting-started--demo-verification)
10. [Troubleshooting & Security Notes](#troubleshooting--security-notes)
11. [Revision History](#revision-history)
12. [Author & Affiliation](#author--affiliation)

---

## Problem Statement & Design Philosophy

Smallholder farms and post-harvest storage facilities frequently face sudden irrigation deficits, thermal scorch, fungal outbreaks, and anaerobic spoilage—often in areas with unreliable cellular or Wi-Fi coverage. Conventional cloud-dependent IoT monitors stop logging and alerting the moment internet access drops.

NutriNova addresses this through three engineering principles:
- **Zero-Cloud Core Loop:** Long-range 433 MHz LoRa telemetry, local LCD/buzzer fail-safes, SQLite logging, VPD physics, Random Forest stress scoring, disease-risk meters, and Pillow/NumPy leaf triage all operate **100% offline**.
- **Hardware-Selectable Network Modes:** A physical push button (`SW3` on `GPIO 26`) switches the Base Station between **Router/Hotspot (`STA`)** mode (unlocking Gemini Vision, Open-Meteo regional weather, and Telegram alerts) and **Standalone SoftAP (`NutriNova-Gateway`)** mode for completely offline field demos.
- **Collision-Free Bidirectional Control:** Operators can silence or re-arm the remote Field Node alarm directly from the desktop hub over 433 MHz LoRa with closed-loop state confirmation.

---

## System Architecture

![Block Diagram](Block-Diagram.jpg)

| Tier | Platform | Primary Responsibilities | Link Interface |
| :--- | :--- | :--- | :--- |
| **Tier 1: Field Node** | `ESP32-DEVKITC-VE` + `SX1278 Ra-02` | Non-blocking `millis()` sensor acquisition (DHT11, MQ-135, Soil v1.2, LM393), local 16x2 LCD readout, autonomous BC547 buzzer fail-safe, SW1/SW2 physical buttons, and downlink `CMD:MUTE` RX. | 433 MHz LoRa (Half-Duplex) |
| **Tier 2: Base Station** | `ESP32 DEVKIT V1 DOIT` + `SX1278 Ra-02` | Receives LoRa JSON frames, attaches RSSI/age/`packet_id` metadata, serves local HTTP REST endpoints (`/api/data`, `/api/mute`), schedules collision-free LoRa downlinks, and toggles `STA` ↔ `SoftAP` via `SW3` (`GPIO 26`) with NVS persistence. | 433 MHz LoRa ↔ 2.4 GHz Wi-Fi |
| **Tier 3: Desktop Hub** | Windows Python 3.10 (`Main_Code.py`) | Event-driven NiceGUI (FastAPI + Vue/Quasar WebSockets) native Edge WebView2 desktop app performing 1 Hz async polling, SQLite persistence, Plotly visualization, Random Forest inference, Hybrid Gemini Vision / Offline CV screening, and agronomic crop planning. | HTTP (`httpx`) + Optional Internet |

---

## RF Link, Telemetry Protocol & Gateway REST API

### 433 MHz LoRa RF Configuration (Identical on Both Nodes)

| Parameter | Setting | Engineering Rationale |
| :--- | :--- | :--- |
| **Frequency** | `433 MHz` (`433E6`) | Sub-GHz penetration through foliage and walls |
| **TX Power** | `+20 dBm` (`PA_BOOST`) | Maximum legal-module link budget for telemetry & mute downlinks |
| **Spreading Factor** | `SF10` | High receiver sensitivity (~`-132 dBm`) while keeping 2.5 s cadence responsive |
| **Signal Bandwidth** | `125 kHz` (`125E3`) | Standard narrowband noise rejection |
| **Coding Rate** | `4/5` (`CR 5`) | Forward error correction with minimal airtime overhead |
| **Private Sync Word** | `0xF3` | Isolates NutriNova traffic from public LoRaWAN (`0x34`) or default (`0x12`) networks |

### RSSI Link Quality Reference

| RSSI Reading | Link Quality | Field Interpretation |
| :--- | :--- | :--- |
| **-30 to -60 dBm** | Very Strong (Bench) | Same room (1–5 m); keep antennas ≥ 1 m apart at `+20 dBm` |
| **-60 to -90 dBm** | Strong | Reliable across rooms, walls, or open plots |
| **-90 to -110 dBm** | Fair | Medium range or heavy concrete/foliage attenuation |
| **-110 to -125 dBm** | Weak (Near Limit) | Approaching SF10 margin; monitor for `STALE (>12s)` warnings |
| **Below -130 dBm** | Drop-Out Zone | Reaches SX1278 sensitivity floor; packet decoding stops |

### Bidirectional Downlink & Closed-Loop Mute Sequence
1. The Desktop Hub sends `POST http://<gateway>/api/mute?state=1` (mute) or `state=0` (unmute).
2. The Base Station queues `CMD:MUTE` or `CMD:UNMUTE` with `pendingRetries = 4` and fires an immediate downlink.
3. Because LoRa is half-duplex, after each subsequent Field Node telemetry uplink, the Field Node immediately calls `LoRa.receive()`. The Base Station waits **60 ms** post-RX before transmitting the downlink—avoiding RF collisions.
4. Once the next Field Node JSON packet reports a matching `"buzzer_muted": true/false`, the Base Station clears the retry queue and the Desktop Hub button exits its `Syncing LoRa Mute...` state.

### Base Station HTTP REST Endpoints (Port 80)

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/` | `GET` | Plain-text health banner confirming gateway version and endpoints |
| `/api/data` | `GET` | Returns latest Field Node JSON merged with gateway metadata (`rssi`, `age_ms`, `packet_id`, `wifi_mode`, `wifi_ip`, `mute_pending`) |
| `/api/mute?state=1\|0` | `GET` / `POST` | Queues a closed-loop `CMD:MUTE` (`1`) or `CMD:UNMUTE` (`0`) 433 MHz LoRa downlink |

**Sample `GET /api/data` Payload:**
```json
{
  "temperature": 27.4,
  "humidity": 62.0,
  "gas_adc": 485,
  "soil_moisture": 58,
  "soil_raw": 2124,
  "light_percent": 74,
  "light_raw": 1210,
  "alert": false,
  "buzzer_muted": false,
  "broadcasting": true,
  "gateway_online": true,
  "has_packet": true,
  "packet_id": 42,
  "rssi": -46,
  "age_ms": 840,
  "wifi_mode": "STA",
  "wifi_ip": "192.168.1.42",
  "mute_pending": false
}
```

---

## Hardware Architecture, BOM & Pin Mapping

![NutriNova Main Schematic](Main_Schematic.jpg)

### Electrical Protection & Power Integrity
- **I2C Voltage Isolation (`BSS138`):** A 4-channel bidirectional MOSFET level shifter bridges the 5V pull-ups on the 16x2 I2C LCD (`HV` side) to ESP32 `IO21`/`IO22` (`LV = 3.3V` side), preventing over-voltage stress on ESP32 I/O pins.
- **MQ-135 5V-to-3.3V Divider (`1 kΩ / 2 kΩ`):** Powers the MQ-135 heater cleanly from `+5V` while capping the analog output `AO` at `IO34` to `5V × (2 kΩ / 3 kΩ) = 3.33V`—protecting the 3.3V ESP32 ADC1 channel.
- **Low-Side NPN Buzzer Driver (`BC547`):** Drives the 5V active buzzer via a `BC547` transistor with a `1 kΩ` base resistor (`R3`) on `IO13`, limiting GPIO source current to ~`2.6 mA`.
- **RF Rail Decoupling (`100 µF` + `0.1 µF`):** Parallel bulk electrolytic and high-frequency ceramic capacitors sit directly across `3.3V` and `GND` beside each Ra-02 transceiver to suppress voltage sags during `+20 dBm` TX bursts and Wi-Fi spikes.
- **Strict ADC1 Isolation:** All analog sensors (`IO32`, `IO34`, `IO35`) use ESP32 `ADC1` channels because `ADC2` channels conflict with the ESP32 Wi-Fi radio.

### Bill of Materials (BOM)

| Subsystem | Component | Qty | Key Specification |
| :--- | :--- | :---: | :--- |
| **Compute & RF** | ESP32-DEVKITC-VE (Field Node) & ESP32 DEVKIT V1 DOIT (Base Station) | 2 | Dual-core 240 MHz, Wi-Fi, 12-bit ADC1 |
| **Compute & RF** | JIVITH Ra-02 (SX1278) 433 MHz LoRa Transceiver + uFL Coil Antenna | 2 | SPI, `+20 dBm` PA_BOOST |
| **Sensors** | DHT11, MQ-135 VOC Gas, Capacitive Soil Moisture v1.2, 4-Pin LM393 LDR | 1 each | Microclimate, VOC spoilage, root moisture, light |
| **Local UI & Controls** | 16x2 I2C LCD (`0x27`), 5V Active Buzzer, Tactile Push Buttons (`SW1–SW3`), Mode LED (`LED1`) | 1 / 1 / 3 / 1 | Local telemetry, alarms, start/mute/Wi-Fi toggles |
| **Protection & Passives** | BSS138 Level Shifter, BC547 NPN, Resistors (`1 kΩ` ×2, `2 kΩ` ×1, `220 Ω` ×1), Caps (`100 µF` ×2, `0.1 µF` ×2) | 1 kit | Level shifting, ADC divider, buzzer driver, RF decoupling |

### Field Node Pin Mapping (`ESP32-DEVKITC-VE`)

| Module / Component | Module Pin | ESP32 Pin | Notes |
| :--- | :--- | :--- | :--- |
| **SX1278 Ra-02 (433 MHz)** | `NSS` / `SCK` / `MISO` / `MOSI` | `IO5` / `IO18` / `IO19` / `IO23` | VSPI bus; attach 433 MHz antenna before power-on |
| **SX1278 Ra-02 (433 MHz)** | `RESET` / `DIO0` | `IO14` / `IO25` | `DIO0` avoids boot-strapping `GPIO 2` |
| **DHT11** | `SIGNAL` | `IO4` | `3.3V` supply |
| **MQ-135 Gas Sensor** | `AO` (via `1 kΩ / 2 kΩ` divider) | `IO34` (ADC1) | `VCC` on `+5V`; divider midpoint tapped to `IO34` |
| **Capacitive Soil v1.2** | `AOUT` | `IO35` (ADC1) | `3.3V` supply; keep top electronics dry |
| **4-Pin LM393 LDR** | `AO` | `IO32` (ADC1) | Inverted analog mapping (`3.3V` supply) |
| **16x2 I2C LCD (via BSS138)** | `SDA` / `SCL` (`LV2` / `LV1`) | `IO21` / `IO22` | `LV = 3.3V`, `HV = +5V`, I2C address `0x27` |
| **5V Active Buzzer (`BC547`)** | Base via `1 kΩ` (`R3`) | `IO13` | Collector → `Buzzer -`, Emitter → `GND` |
| **Start/Stop Button (`SW1`)** | Diagonal pins | `IO26` ↔ `GND` | `INPUT_PULLUP` (50 ms non-blocking debounce) |
| **Local Mute Button (`SW2`)** | Diagonal pins | `IO27` ↔ `GND` | `INPUT_PULLUP` (50 ms non-blocking debounce) |

### Base Station Pin Mapping (`ESP32 DEVKIT V1 DOIT`)

| Module / Component | Module Pin | ESP32 Pin | Notes |
| :--- | :--- | :--- | :--- |
| **SX1278 Ra-02 (433 MHz)** | `NSS` / `SCK` / `MISO` / `MOSI` | `D5` / `D18` / `D19` / `D23` | `3.3V` + `100 µF` & `0.1 µF` decoupling |
| **SX1278 Ra-02 (433 MHz)** | `RESET` / `DIO0` | `D14` / `D25` | All 4 Ra-02 `GND` pins grounded |
| **Wi-Fi Mode Button (`SW3`)** | Diagonal pins | `D26` ↔ `GND` | Toggles `STA` ↔ `SoftAP` live & saves to NVS |
| **Mode Status LED (`LED1`)** | Anode via `220 Ω` (`R4`) | `D27` → `GND` | `ON` = SoftAP (`192.168.4.1`), `OFF` = Router/Hotspot (`STA`) |

---

## Sensor Calibration & Optimal Field Placement

### Firmware Calibration & Fail-Safe Constants (`NutriNova_TX_FieldNode.ino`)

| Constant | Default Value | Purpose |
| :--- | :--- | :--- |
| `SOIL_DRY_ADC` / `SOIL_WET_ADC` | `3150` / `1380` | 12-bit ADC endpoints mapped linearly to `0%` (air) and `100%` (water line) |
| `LDR_DARK_ADC` / `LDR_BRIGHT_ADC` | `4095` / `200` | Inverted LM393 `AO` mapping to `0%` (dark) and `100%` (direct sunlight) |
| `GAS_THRESHOLD` | `1500` ADC | Offline VOC spoilage/decomposition alert limit (scaled for 1k/2k divider) |
| `TEMP_LIMIT` / `SOIL_DRY_LIMIT` | `35.0 °C` / `25%` | Autonomous offline Field Node buzzer fail-safe limits |
| `SAMPLE_INTERVAL_MS` | `2500 ms` | Sensor sampling & LoRa TX interval leaving a wide downlink RX window |

### Optimal Vertical Field Placement

| Vertical Zone | Component | Placement Guideline |
| :--- | :--- | :--- |
| **Sky & RF Zone** (120 cm+) | 433 MHz LoRa Antenna & LM393 LDR | Mount antenna strictly vertical above foliage; angle LDR toward open sky with no shadows. |
| **Crop Canopy Zone** (30–90 cm) | ESP32 Enclosure, DHT11, MQ-135 | Keep DHT11 shaded inside a ventilated cover at leaf height; mount MQ-135 lower (15–30 cm) and at least 15 cm away from the DHT11 so the MQ-135 heater does not skew temperature readings. |
| **Soil Root Zone** (0 cm) | Capacitive Soil Sensor v1.2 | Insert vertically 5–10 cm from stem only up to the white marker line; seal/keep top PCB dry. |

---

## Agronomic Physics, Edge-AI & Hybrid Vision Engine

### 1. Vapor Pressure Deficit (Tetens Physics)
Calculated on every packet to quantify plant transpiration demand:

$$
VP_{\text{sat}}(T) = 0.61078 \exp\left(\frac{17.27\,T}{T + 237.3}\right) \quad [\text{kPa}]
$$

$$
\text{VPD} = VP_{\text{sat}}(T)\left(1 - \frac{RH}{100}\right) \quad [\text{kPa}]
$$

Values above `1.6 kPa` flag elevated transpiration stress; values above `2.0 kPa` trigger stomatal-closure alerts.

### 2. Priority-Ordered Deterministic Diagnostic Cascade
Synced dynamically to the active Crop Profile (`Groundnuts`, `Tomatoes`, `Millets`, or any custom crop added in the UI):

| Priority | Trigger Condition | Diagnostic Classification | Severity |
| :---: | :--- | :--- | :--- |
| 1 | `soil < soil_dry` | Severe Moisture Deficit | High |
| 2 | `soil > soil_wet` AND `gas > gas_limit` | Waterlogging & Root Rot Risk | Critical |
| 3 | `temp > temp_limit` AND `light > 75%` | **Solar Heat Scorch** *(LM393 fusion)* | High |
| 4 | `temp > temp_limit` AND `light < 20%` | **Enclosed Thermal Buildup** *(LM393 fusion)* | High |
| 5 | `vpd > 2.0 kPa` OR `temp > temp_limit` | Canopy Thermal / VPD Stress | High |
| 6 | `hum > 82%` AND `gas > gas_limit` | Fungal Foliar Hazard | Moderate |
| 7 | `gas > gas_limit` | VOC / Spoilage Hazard | Critical |
| 8 | All metrics inside bounds | Optimal Growth Conditions | Nominal |

### 3. Edge-AI Random Forest Stress Classifier
- **Model:** `scikit-learn` `RandomForestClassifier` (`n_estimators=50`, `max_depth=5`, `random_state=42`).
- **5-Feature Input Vector:** `[Temperature (°C), Humidity (%), VOC Gas (ADC), Soil Moisture (%), VPD (kPa)]`.
- **Training Regimes:** 500 nominal healthy samples (`Class 0`), 200 drought/heat stress samples (`Class 1`), and 200 waterlogged/anaerobic VOC samples (`Class 1`), delivering `< 1 ms` CPU stress-probability inference per packet.

### 4. Hybrid Pest & Disease Triage (Gemini Vision + Offline CV Fallback)
- **Online Path (Gemini REST API):** Sends the uploaded leaf image (`base64` `inline_data`) plus live Field Node telemetry (`Temp`, `RH`, `VPD`, `Soil`, `Light`, `Gas`) to the selected Gemini model (`gemini-4-hydrogen`, `gemini-3.5-flash-lite`, `gemini-4-neon`, or `gemini-4-carbon`) for species-level screening and organic remediation advice.
- **Automatic Offline Fallback (Pillow + NumPy):** Activates seamlessly when offline, when no API key is saved, or when **Force Offline Fallback Mode** is toggled for demos:
  1. Resizes the image to `256 × 256` and performs vectorized RGB → HSV conversion.
  2. Isolates plant tissue foreground (`S > 0.14`, `0.10 < V < 0.96`).
  3. Quantifies **Healthy Green** (`68°–165°`), **Chlorosis/Yellowing** (`36°–68°`, flags at `≥ 18%`), **Necrotic Brown/Dark Lesions** (`< 36°` or `> 330°`, flags at `≥ 12%`), **Powdery White Patches** inside the foliage bounding box (`≥ 12%`), and **Spatial Gradient Edge Irregularity** (`> 0.085`) for chewing-pest damage.

### 5. Epidemiological Risk & Crop Planner Engines
- **4 Real-Time Risk Meters (0–100%):** Continuously evaluates *Fungal Blight / Leaf Spot*, *Powdery Mildew*, *Root Rot / Anaerobic Decay*, and *Sucking Pests (Aphids/Mites)* from live canopy telemetry, optionally boosted by **Open-Meteo** 3-day regional rain probability (keyless API, defaults to Bengaluru `12.90, 77.58`).
- **Built-In Crop Profiles & Suitability Scoring:** Compares rolling 30-packet SQLite averages against each crop's ideal envelope with bounded penalties to score crops `0–100%` (`Optimal ≥ 80%`, `Suitable ≥ 60%`, `Marginal < 60%`):

| Crop Profile | Max Temp | Soil Dry / Wet Alert | VOC Limit | Typical Cycle | Recommended Windows |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Groundnuts** | `35.0 °C` | `25%` / `85%` | `1500` ADC | `115 days` | Kharif (Jun–Jul) \| Rabi/Summer (Dec–Jan) |
| **Tomatoes** | `32.0 °C` | `40%` / `80%` | `1200` ADC | `95 days` | Kharif (Jun–Jul) \| Rabi (Oct–Nov) \| Summer (Jan–Feb) |
| **Millets** | `38.0 °C` | `15%` / `90%` | `1800` ADC | `90 days` | Kharif (Jun–Aug) \| Rabi (Sep–Nov) |

---

## Desktop Control Hub (v4.0) & SQLite Schema

Built with **NiceGUI** inside a standalone native **Microsoft Edge WebView2** desktop window (`1400 × 880`, minimum `1180 × 740`). Quasar `keep-alive` tab panels preserve Plotly WebGL/SVG canvases across tab switches while WebSocket DOM mutations eliminate page reruns and screen dimming.

### Four Interactive Tabs
1. **Live Telemetry:** Connection bar, Base Station `AP`/`STA` mode badge, **Remote Mute Field Buzzer** button, 8 KPI cards, dynamic advisory banner, 3 crop-synced Plotly radial gauges, dual-axis historical trendline (last 100 packets), SQLite table, and one-click CSV export (up to 10,000 rows).
2. **Pest & Disease Triage:** Drag-and-drop leaf photo upload (`JPG`/`PNG`), Hybrid Gemini Vision / Offline CV screening readout, Open-Meteo lat/lon weather bar, and 4 live epidemiological disease-risk meters.
3. **Input & Crop Planner:** Persistent sowing-date tracker (`YYYY-MM-DD`), automatic **Days After Sowing (DAS)** & phenological stage progress bar, live sensor guardrails (e.g., delaying top-dressing on dry soil or foliar spray before rain/midday heat), interactive NPK fertilizer checklist, and multi-crop suitability cards.
4. **Gemini API Hub:** Local SQLite API key vault, model switcher, **Force Offline Fallback** demo toggle, API latency ping test, and a live telemetry-injected Agronomist Q&A console.

### Local SQLite Schema (`nutrinova_lora.db`)

| Table | Columns | Purpose |
| :--- | :--- | :--- |
| `telemetry` | `timestamp, temp, hum, gas, soil, light, vpd, rssi, status, risk` | Full packet audit trail powering charts, suitability averages & CSV export |
| `app_settings` | `key (PK), value` | Persists `gateway_host`, `gemini_key`, `gemini_model`, `lat`, and `lon` |
| `crop_plans` | `crop (PK), sowing_date` | Stores ISO sowing/transplant dates per crop for DAS & harvest math |
| `input_tasks` | `crop, task_id (Composite PK), done` | Persists fertilizer and field-input checklist completion states |

---

## Repository Structure

```text
nutri-nova/
├── Arduino_IDE_Main_Code_RX_BaseStation_WiFi_Gateway_ESP32/  # Tier 2: Base Station LoRa-to-Wi-Fi Gateway (.ino)
├── Arduino_IDE_Main_Code_TX_FieldNode_ESP32/                 # Tier 1: Field Node TX + Remote Mute RX (.ino)
├── Python_Old_Versions/                                      # Archived prototypes (v1.0–v3.0)
├── Schematics/                                               # Supporting EasyEDA exports & subsystem diagrams
├── Block-Diagram.jpg                                         # Three-Tier System Architecture Block Diagram
├── Main_Schematic.jpg                                        # Full EasyEDA System Schematic (Field Node + Base Station)
├── Main_Code.py                                              # Tier 3: NiceGUI v4.0 Standalone Desktop Hub
├── .gitignore                                                # Excludes venv/, caches, CSVs, logs & local SQLite DB
└── README.md
```

---

## Getting Started & Demo Verification

### 1. Flash ESP32 Firmware (Arduino IDE)
Install these libraries via the Arduino Library Manager:
- `LoRa` by Sandeep Mistry
- `DHT sensor library` by Adafruit
- `LiquidCrystal_I2C`

Steps:
1. Open the sketch inside `Arduino_IDE_Main_Code_RX_BaseStation_WiFi_Gateway_ESP32/` and set `STA_SSID` and `STA_PASS` to your 2.4 GHz Wi-Fi router or smartphone hotspot credentials.
2. Verify both 433 MHz uFL antennas are firmly clicked onto the Ra-02 modules before powering on either board.
3. Flash `Arduino_IDE_Main_Code_TX_FieldNode_ESP32/` to the Field Node (`ESP32-DEVKITC-VE`) and `Arduino_IDE_Main_Code_RX_BaseStation_WiFi_Gateway_ESP32/` to the Base Station (`ESP32 DEVKIT V1 DOIT`) at `115200` baud.

### 2. Install Python Dependencies
Requires **Python 3.10+** and **Microsoft Edge WebView2 Runtime** (pre-installed on Windows 10/11).

```powershell
git clone [https://github.com/MechEngineerDhruv/nutri-nova.git](https://github.com/MechEngineerDhruv/nutri-nova.git)
cd nutri-nova
python -m venv venv
.\venv\Scripts\activate
pip install nicegui pywebview httpx plotly pandas scikit-learn "numpy<2" pillow
```

### 3. Launch & Verify the Full Pipeline

```powershell
python Main_Code.py
```

1. **Connect Wi-Fi Gateway:** Enter `192.168.4.1` (SoftAP mode) or `nutrinova-gw.local` / your router-assigned IP (STA mode) in the left drawer and click **Start Link**.
2. **Start Field Telemetry:** Press physical **Button 1 (`SW1`, `IO26`)** on the Field Node; verify the top badge flips from `FIELD STANDBY` to `LIVE` and packets begin incrementing.
3. **Verify Hardware Wi-Fi Toggle:** Tap **Button `SW3` (`D26`)** on the Base Station to toggle live between Router (`LED1` OFF) and `NutriNova-Gateway` SoftAP (`LED1` ON); confirm the header `MODE:` chip updates automatically.
4. **Verify Closed-Loop Remote Mute:** Trigger an alert (e.g., dry soil or alcohol vapor near MQ-135), click **Mute Field Buzzer** in the header, and confirm the Field Node LCD displays `Remote Command / Buzzer MUTED` and silences the buzzer within one LoRa cycle.
5. **Verify Hybrid Vision & Offline Fallback:** Optionally save a Google AI Studio key in **Gemini API Hub** → click **Test Connection**, upload a leaf photo in **Pest & Disease Triage**, then toggle **Force Offline Fallback Mode** to demonstrate seamless offline CV screening.

---

## Troubleshooting & Security Notes

- **Windows `Vue failed to load` (MSHTML fallback):** `Main_Code.py` routes the Edge WebView2 profile cache to `%TEMP%\nutrinova_webview2` to prevent permission errors under Microsoft Store Python. If the warning persists, upgrade `pywebview pythonnet clr-loader` and repair/install the **Microsoft Edge WebView2 Evergreen Standalone Runtime (x64)** as Administrator.
- **mDNS (`nutrinova-gw.local`) not resolving on Windows:** Check the Base Station Serial Monitor (`115200` baud) for its printed IPv4 address (or use `192.168.4.1` in SoftAP mode) and enter the raw IP directly in the Gateway Host box.
- **Credential & Database Hygiene:** `nutrinova_lora.db` stores your local Gemini API key and telemetry history—it is excluded via `.gitignore` and must never be committed. Replace real `STA_SSID`/`STA_PASS` credentials in the Base Station firmware with placeholders before pushing to a public repository.

---

## Revision History

- **v1.0:** Single-ESP32 Wi-Fi prototype with Streamlit dashboard, Tetens VPD, Random Forest classifier, SQLite logging, and Telegram alerts.
- **v2.0 / v2.1:** Added 4-pin LM393 light-aware thermal rules, dual-ESP32 433 MHz LoRa link, non-blocking `millis()` buttons, `DIO0` relocated to `GPIO 25`, and `numpy<2` compatibility hardening.
- **v3.0:** Upgraded to async Wi-Fi HTTP gateway polling (`httpx`) with `packet_id` deduplication and migrated UI to event-driven NiceGUI + Edge WebView2 native desktop window.
- **v4.0:** Added closed-loop remote buzzer muting (`/api/mute`), Base Station hardware Wi-Fi mode switch (`GPIO 26`) with NVS persistence, Hybrid Gemini Vision + Offline Pillow/NumPy CV leaf triage, Input & Crop Planner, and dedicated Gemini API Hub tab.

---

## Author & Affiliation

**Dhruv UP**  
Department of Mechanical Engineering  
Atria Institute of Technology, Bengaluru, Karnataka, India  
GitHub: [@MechEngineerDhruv](https://github.com/MechEngineerDhruv)