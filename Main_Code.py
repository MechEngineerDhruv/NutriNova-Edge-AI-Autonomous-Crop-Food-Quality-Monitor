"""
===============================================================================
PROJECT:  NutriNova — Edge-AI Autonomous Crop & Food Quality Monitor
AUTHOR:   Dhruv UP (1AT24ME008)
MODULE:   Tier 3 — Standalone Windows Desktop Control Hub (NiceGUI + WebView2)
STACK:    Python 3.10 | NiceGUI (FastAPI + Vue/Quasar WebSockets) | pywebview
          Microsoft Edge WebView2 | Plotly | SQLite3 | scikit-learn | httpx
          Pillow (Offline CV Fallback) | Gemini REST Vision API (Hybrid)

ARCHITECTURAL OVERVIEW (FOR EVALUATORS):
  - Bidirectional Wireless Telemetry Pipeline:
      Field Node (Sensors + ESP32) <--[433 MHz LoRa]--> Base Station (ESP32)
      Base Station <--[Local Wi-Fi HTTP /api/data & /api/mute]--> Desktop App
  - Four Event-Driven Quasar Tabs (Zero Reruns / Zero Screen Dimming):
      1. Live Telemetry: KPIs, Plotly gauges, trendlines, SQLite log, and a
         dedicated Remote Buzzer Mute/Unmute actuator button.
      2. Pest & Disease Triage: Hybrid leaf-image screener (Gemini Vision REST
         API with automatic Pillow/NumPy offline CV fallback) + real-time
         epidemiological disease-risk meters + Open-Meteo regional weather.
      3. Input & Crop Planner: Persistent sowing/harvest tracker (DAS),
         stage-based NPK fertilizer checklist with live sensor guardrails, and
         soil/weather crop suitability hints.
      4. Gemini API Hub: Dedicated API key vault (SQLite), model selector,
         Hybrid vs. Force-Offline demo toggle, ping test, and live Q&A.

CHANGELOG / REVISION HISTORY:
  - v1.0 (Initial Prototype — Wi-Fi + Streamlit MVP):
      * Built single-ESP32 Wi-Fi telemetry dashboard in Streamlit.
      * Integrated DHT11, MQ-135 VOC gas sensor, and Capacitive Soil Moisture
        v1.2 with strict ESP32 ADC1 channel isolation.
      * Implemented Tetens VPD calculation, Dynamic Crop Profiles (Groundnuts,
        Tomatoes, Millets + custom CRUD), Random Forest stress classifier,
        local SQLite persistence, and throttled Telegram Bot alerts.
  - v2.0 (Long-Range Field Upgrade — 4-Pin LM393 LDR + Dual-ESP32 LoRa):
      * Added 4-pin LM393 photosensitive LDR module (AO on GPIO 32) with
        inverted ADC calibration to distinguish Solar Heat Scorch from
        Enclosed Thermal Buildup.
      * Upgraded field link to dual-ESP32 JIVITH Ra-02 (SX1278, 433 MHz) LoRa
        transceivers with live RSSI monitoring and USB Serial (`pyserial`).
      * Added one-click CSV export of SQLite telemetry records for evaluation.
  - v2.1 (Hardware & Runtime Hardening):
      * Relocated LoRa `DIO0` from boot-strapping GPIO 2 to GPIO 25 and
        refactored Field Node firmware to non-blocking `millis()` button logic.
      * Resolved Python `numpy`/`scikit-learn` C-API binary compatibility.
  - v3.0 (LoRa-to-Wi-Fi Gateway + NiceGUI Native Desktop App):
      * Replaced USB Serial link with async Wi-Fi HTTP polling (`httpx`)
        against the Base Station LoRa-to-Wi-Fi gateway with `packet_id`
        deduplication and stale-link watchdog.
      * Ported full dashboard from Streamlit to event-driven NiceGUI
        (FastAPI + Vue/Quasar WebSockets) in native Windows Edge WebView2 mode.
  - v4.0 (Current — Bidirectional Mute, Hybrid Gemini Vision & Crop Planners):
      * Added dedicated Remote Buzzer Mute/Unmute button backed by closed-loop
        HTTP `/api/mute` -> 433 MHz LoRa downlink confirmation (`buzzer_muted`).
      * Added Base Station Wi-Fi mode telemetry (`AP` vs `STA` hardware toggle).
      * Added Pest & Disease Triage tab with Hybrid Gemini Vision API +
        automatic offline Pillow/NumPy visual lesion screening, microclimate
        epidemiological risk indicators, and Open-Meteo regional weather.
      * Added Input & Crop Planner tab with SQLite-persisted sowing dates,
        DAS growth stage tracking, sensor-guarded fertilizer checklists, and
        multi-crop suitability scoring.
      * Added dedicated Gemini API Hub tab for key storage, model switching,
        Force-Offline demo testing, connection checks, and telemetry Q&A.
===============================================================================
"""

# --- Standard Library Imports ---
import os                                          # OS file path utilities (WebView2 cache path)
import tempfile                                    # Writable Windows %TEMP% directory lookup
import base64                                      # Encodes uploaded leaf photos for preview & Gemini REST API
import io                                          # In-memory byte streams for Pillow image decoding
import math                                        # Exponential math for Tetens VPD equation
import sqlite3                                     # Lightweight serverless SQL database for offline persistence
import time                                        # Epoch timestamps for API latency & Telegram cooldowns
from datetime import date, datetime, timedelta     # Calendar arithmetic for DAS, harvest windows & log timestamps
from multiprocessing import freeze_support         # Required on Windows for safe pywebview subprocess spawning
from typing import Any, Dict, List, Optional, Tuple

# --- Third-Party Scientific, Networking & UI Imports ---
import httpx                                       # Non-blocking async HTTP client (Gateway, Gemini, Open-Meteo, Telegram)
import numpy as np                                 # Vectorized array math (HSV leaf triage & ML synthetic dataset)
import pandas as pd                                # Tabular SQLite queries, rolling averages & CSV export
import plotly.graph_objects as go                  # Interactive radial gauges & multi-axis line charts
from nicegui import Client, app, ui                # Event-driven FastAPI + Vue/Quasar WebSocket UI framework
from PIL import Image                              # Lightweight image loader/resizer for offline CV leaf fallback
from plotly.subplots import make_subplots          # Dual Y-axis subplot builder for multi-sensor trendline
from sklearn.ensemble import RandomForestClassifier  # Edge-AI ensemble classifier for crop stress probability

# ============================================================================
# 1. NATIVE WINDOWS DESKTOP CONFIGURATION (PYWEBVIEW + EDGE WEBVIEW2)
# ============================================================================
# Kept at module scope so the Windows `pywebview` subprocess inherits these
# window flags cleanly without losing downloads or Edge WebView2 rendering.

app.native.window_args['resizable'] = True         # Allow operator to resize/maximize the desktop window
app.native.window_args['min_size'] = (1180, 740)   # Enforce minimum viewport so 4-column KPI grids never wrap awkwardly
app.native.start_args['gui'] = 'edgechromium'      # Force modern Chromium-based Edge WebView2 (supports Vue 3 import maps)
app.native.settings['ALLOW_DOWNLOADS'] = True      # Permit native file-save dialogs for SQLite CSV exports
# Point WebView2 profile/cache to writable %TEMP% (avoids permission blocks in sandboxed Windows Store Python)
app.native.start_args['storage_path'] = os.path.join(tempfile.gettempdir(), 'nutrinova_webview2')

# ============================================================================
# 2. AGRONOMIC KNOWLEDGE BASE (SOWING WINDOWS, FERTILIZER PLANS, ENVELOPES)
# ============================================================================
# Evaluators: Used by the Input & Crop Planner for sowing/harvest schedules,
# NPK stage checklists, and soil/weather suitability scoring.
# Schema per crop:
#   - seasons / duration_days : Regional Indian cropping windows & total cycle length
#   - ideal_temp/hum/soil/light: (min, max) optimal agronomic envelope for suitability scoring
#   - stages                  : List of (start_DAS, end_DAS, stage_label) tuples
#   - schedule                : List of (unique_task_id, target_DAS, title, dosage_description) tuples

CROP_KNOWLEDGE: Dict[str, Dict[str, Any]] = {
    'Groundnuts': {
        'seasons': 'Kharif (Jun–Jul) | Rabi/Summer (Dec–Jan)',
        'duration_days': 115,
        'ideal_temp': (24.0, 32.0),
        'ideal_hum': (50.0, 75.0),
        'ideal_soil': (40, 70),
        'ideal_light': (60, 100),
        'stages': [
            (0, 15, 'Germination & Emergence'),
            (16, 40, 'Vegetative Growth'),
            (41, 75, 'Flowering & Pegging'),
            (76, 115, 'Pod Filling & Maturity'),
        ],
        'schedule': [
            ('gn_basal', 0, 'Basal Dose (Sowing)', 'NPK 20:40:40 kg/ha + Rhizobium seed treatment'),
            ('gn_gypsum', 35, 'Pegging Calcium Boost', 'Apply Gypsum 250–400 kg/ha near root zone at flowering'),
            ('gn_micro', 55, 'Pod-Fill Foliar Spray', '0.5% Zinc Sulphate + 0.2% Boron foliar spray (cool hours)'),
            ('gn_stop', 100, 'Pre-Harvest Dry-Down', 'Withhold irrigation 10–15 days before lifting pods'),
        ],
    },
    'Tomatoes': {
        'seasons': 'Kharif (Jun–Jul) | Rabi (Oct–Nov) | Summer (Jan–Feb)',
        'duration_days': 95,
        'ideal_temp': (20.0, 29.0),
        'ideal_hum': (55.0, 75.0),
        'ideal_soil': (55, 78),
        'ideal_light': (55, 95),
        'stages': [
            (0, 14, 'Transplant Establishment'),
            (15, 35, 'Vegetative & Staking'),
            (36, 65, 'Flowering & Fruit Set'),
            (66, 95, 'Fruit Ripening & Picking'),
        ],
        'schedule': [
            ('tm_basal', 0, 'Basal Dressing', 'Well-rotted FYM + NPK 50:60:50 kg/ha before transplanting'),
            ('tm_top1', 25, 'Vegetative Top-Dress', 'Nitrogen top-dress (Urea 25 kg/ha) + earthing up'),
            ('tm_cal', 45, 'Blossom-End Rot Guard', 'Calcium Nitrate foliar/drip feed + Potash boost'),
            ('tm_potash', 65, 'Fruit Quality Feed', 'Potassium Sulphate (0:0:50) for uniform ripening'),
        ],
    },
    'Millets': {
        'seasons': 'Kharif (Jun–Aug) | Rabi (Sep–Nov)',
        'duration_days': 90,
        'ideal_temp': (25.0, 36.0),
        'ideal_hum': (35.0, 65.0),
        'ideal_soil': (25, 60),
        'ideal_light': (65, 100),
        'stages': [
            (0, 14, 'Emergence & Thinning'),
            (15, 35, 'Tillering / Vegetative'),
            (36, 65, 'Panicle Initiation & Flowering'),
            (66, 90, 'Grain Filling & Harvest'),
        ],
        'schedule': [
            ('ml_basal', 0, 'Basal Application', 'FYM 5 t/ha + 50% N, 100% P & K (20:20:20 kg/ha)'),
            ('ml_top1', 25, 'Tillering Top-Dress', 'Remaining 50% Nitrogen after light rain or irrigation'),
            ('ml_weed', 30, 'Inter-Cultivation', 'Shallow hoeing to conserve root-zone soil moisture'),
            ('ml_bird', 70, 'Grain Maturity Watch', 'Check ear-head moisture; harvest when grains turn hard'),
        ],
    },
}

# Fallback agronomic template applied automatically to any user-created custom crop profile
DEFAULT_CROP_KNOWLEDGE: Dict[str, Any] = {
    'seasons': 'Kharif (Jun–Jul) | Rabi (Oct–Nov)',
    'duration_days': 100,
    'ideal_temp': (22.0, 32.0),
    'ideal_hum': (45.0, 75.0),
    'ideal_soil': (40, 75),
    'ideal_light': (50, 95),
    'stages': [
        (0, 15, 'Establishment'),
        (16, 45, 'Vegetative'),
        (46, 75, 'Reproductive'),
        (76, 100, 'Maturity'),
    ],
    'schedule': [
        ('cu_basal', 0, 'Basal Fertilizer', 'Apply balanced NPK basal dose + organic compost'),
        ('cu_top1', 30, 'Mid-Season Top-Dress', 'Split Nitrogen application when soil is moderately moist'),
        ('cu_micro', 55, 'Flowering Micronutrients', 'Foliar micronutrient spray during low-wind morning hours'),
    ],
}

# Recommended current Gemini API multimodal models (Selectable in Gemini API Tab)
GEMINI_MODELS = [
    'gemini-4-hydrogen',
    'gemini-3.5-flash-lite',
    'gemini-4-neon',
    'gemini-4-carbon',
]

# ============================================================================
# 3. SHARED BACKEND RESOURCES (SQLITE DATABASE + RANDOM FOREST AI MODEL)
# ============================================================================
DB_PATH = 'nutrinova_lora.db'                      # Local SQLite file stored in working directory (gitignored)
db_conn: Optional[sqlite3.Connection] = None       # Shared DB handle initialized on FastAPI startup
ai_model: Optional[RandomForestClassifier] = None  # Pre-trained Edge-AI model shared across UI sessions


def init_backend() -> None:
    """Runs once in the FastAPI server process (skipped by pywebview subprocess)."""
    global db_conn, ai_model

    # `check_same_thread=False` allows FastAPI async worker threads to share the SQLite connection safely
    db_conn = sqlite3.connect(DB_PATH, check_same_thread=False)

    # Table 1: Live LoRa Telemetry Log
    db_conn.execute('''
        CREATE TABLE IF NOT EXISTS telemetry (
            timestamp TEXT,
            temp REAL,
            hum REAL,
            gas INTEGER,
            soil INTEGER,
            light INTEGER,
            vpd REAL,
            rssi INTEGER,
            status TEXT,
            risk TEXT
        )
    ''')
    # Table 2: Persistent Settings (Gemini API Key, Model, Location Coordinates)
    db_conn.execute('''
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    ''')
    # Table 3: Crop Sowing Dates for DAS & Harvest Tracking
    db_conn.execute('''
        CREATE TABLE IF NOT EXISTS crop_plans (
            crop TEXT PRIMARY KEY,
            sowing_date TEXT
        )
    ''')
    # Table 4: Fertilizer / Input Schedule Completion State
    db_conn.execute('''
        CREATE TABLE IF NOT EXISTS input_tasks (
            crop TEXT,
            task_id TEXT,
            done INTEGER,
            PRIMARY KEY (crop, task_id)
        )
    ''')
    db_conn.commit()

    # Train lightweight Edge-AI Random Forest Classifier (5 microclimate features)
    # Feature vector order: [Temperature (°C), Humidity (%), VOC Gas (ADC), Soil Moisture (%), VPD (kPa)]
    # Synthetic Gaussian clusters model three physical regimes for deterministic offline probability scoring:
    #   - Class 0 (Healthy)      : 500 nominal samples (~25°C, 60% RH, 500 ADC, 60% soil, 1.0 kPa VPD)
    #   - Class 1 (Drought)      : 200 hot/dry samples (~32°C, 40% RH, 15% soil, 2.2 kPa VPD)
    #   - Class 1 (Root Rot/VOC) : 200 wet/gaseous samples (~28°C, 85% RH, 2000 ADC, 95% soil, 0.5 kPa VPD)
    np.random.seed(42)
    healthy = np.random.normal(loc=[25, 60, 500, 60, 1.0], scale=[3, 10, 100, 10, 0.2], size=(500, 5))
    stress_drought = np.random.normal(loc=[32, 40, 600, 15, 2.2], scale=[2, 10, 100, 5, 0.2], size=(200, 5))
    stress_rot = np.random.normal(loc=[28, 85, 2000, 95, 0.5], scale=[2, 5, 300, 3, 0.1], size=(200, 5))

    X = np.vstack((healthy, stress_drought, stress_rot))
    y = np.hstack((np.zeros(500), np.ones(400)))   # Binary labels: 0 = Safe, 1 = Stress/Spoilage Risk

    # Shallow 50-tree ensemble keeps inference under ~1 ms per LoRa packet on CPU
    model = RandomForestClassifier(n_estimators=50, max_depth=5, random_state=42)
    model.fit(X, y)
    ai_model = model


def shutdown_backend() -> None:
    """Gracefully closes SQLite file handles when the desktop application exits."""
    if db_conn is not None:
        db_conn.close()


# Register FastAPI server lifecycle hooks so DB/ML initialize once before any UI client connects
app.on_startup(init_backend)
app.on_shutdown(shutdown_backend)


# SQLite Persistence Helpers
def load_setting(key: str, default: str = '') -> str:
    """Reads a persisted key-value setting from `app_settings`, returning `default` if absent."""
    if db_conn is None:
        return default
    row = db_conn.execute('SELECT value FROM app_settings WHERE key = ?', (key,)).fetchone()
    return str(row[0]) if row else default


def save_setting(key: str, value: str) -> None:
    """Upserts a key-value setting (API key, gateway IP, coordinates) into SQLite."""
    if db_conn is None:
        return
    db_conn.execute('INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)', (key, value))
    db_conn.commit()


def load_sowing_date(crop: str) -> str:
    """Loads a crop's saved ISO sowing date; defaults to 20 days ago for immediate demo visibility."""
    if db_conn is None:
        return (date.today() - timedelta(days=20)).isoformat()
    row = db_conn.execute('SELECT sowing_date FROM crop_plans WHERE crop = ?', (crop,)).fetchone()
    return str(row[0]) if row else (date.today() - timedelta(days=20)).isoformat()


def save_sowing_date(crop: str, iso_date: str) -> None:
    """Persists a crop's sowing/transplant date in ISO YYYY-MM-DD format."""
    if db_conn is None:
        return
    db_conn.execute('INSERT OR REPLACE INTO crop_plans (crop, sowing_date) VALUES (?, ?)', (crop, iso_date))
    db_conn.commit()


def load_task_done(crop: str, task_id: str) -> bool:
    """Returns whether a specific fertilizer/input checklist step has been marked complete."""
    if db_conn is None:
        return False
    row = db_conn.execute(
        'SELECT done FROM input_tasks WHERE crop = ? AND task_id = ?', (crop, task_id)
    ).fetchone()
    return bool(row[0]) if row else False


def save_task_done(crop: str, task_id: str, done: bool) -> None:
    """Persists completion status (0/1) for a crop's fertilizer checklist item."""
    if db_conn is None:
        return
    db_conn.execute(
        'INSERT OR REPLACE INTO input_tasks (crop, task_id, done) VALUES (?, ?, ?)',
        (crop, task_id, 1 if done else 0),
    )
    db_conn.commit()


# ============================================================================
# 4. AGRONOMIC PHYSICS, EPIDEMIOLOGICAL RISK & OFFLINE LEAF CV ENGINE
# ============================================================================
def calculate_vpd(temp: float, hum: float) -> float:
    """Computes Vapor Pressure Deficit (kPa) via the Tetens saturation equation."""
    if temp == 0 and hum == 0:
        return 0.0
    # Saturation vapor pressure (kPa) at air temperature T (°C)
    vp_sat = 0.61078 * math.exp((17.27 * temp) / (temp + 237.3))
    # VPD = VP_sat - VP_actual; values > 1.6 kPa indicate elevated transpiration stress
    return round(vp_sat - (vp_sat * (hum / 100.0)), 2)


def predict_plant_condition(
    temp: float, hum: float, gas: int, soil: int, vpd: float, light: int, profile: Dict[str, Any]
) -> Tuple[str, str, str]:
    """Deterministic multi-sensor agronomic heuristic synced to active Crop Profile."""
    # Priority-ordered rule cascade: highest-urgency root/spoilage hazards are evaluated first
    if soil < profile['soil_dry']:
        return ('Severe Moisture Deficit', 'High', 'Root zone depleted. Trigger drip irrigation immediately.')
    if soil > profile['soil_wet'] and gas > profile['gas']:
        return ('Waterlogging & Root Rot Risk', 'Critical', 'Anaerobic root decomposition detected. Cease irrigation.')
    # Light-aware thermal fusion (4-pin LM393 LDR + DHT11): separates outdoor sunburn from indoor heat buildup
    if temp > profile['temp_limit'] and light > 75:
        return ('Solar Heat Scorch', 'High', 'Intense direct sunlight & high heat. Deploy physical shade netting.')
    if temp > profile['temp_limit'] and light < 20:
        return ('Enclosed Thermal Buildup', 'High', 'High heat detected in dark/storage space. Open vents immediately.')
    if vpd > 2.0 or temp > profile['temp_limit']:
        return ('Canopy Thermal / VPD Stress', 'High', 'High VPD forcing stomatal closure. Deploy shade nets or misting.')
    if hum > 82.0 and gas > profile['gas']:
        return ('Fungal Foliar Hazard', 'Moderate', 'High humidity and VOCs promote fungal spread. Improve canopy airflow.')
    if gas > profile['gas']:
        return ('VOC / Spoilage Hazard', 'Critical', 'Elevated decomposition gases detected. Inspect produce immediately.')
    return ('Optimal Growth Conditions', 'Nominal', 'Microclimate balanced. Maintain standard fertigation schedule.')


def compute_disease_risks(
    temp: float, hum: float, soil: int, gas: int, vpd: float, light: int, rain_prob: Optional[int] = None
) -> Dict[str, Tuple[int, str]]:
    """
    Computes 0–100% epidemiological risk scores from live microclimate telemetry
    (plus regional rain probability when Open-Meteo is online). Works 100% offline.
    """
    # Optional regional precipitation boost (0 when offline/SoftAP, up to +25 pts at 100% rain prob)
    rain_boost = int((rain_prob or 0) * 0.25)

    # 1. Early / Late Blight & Leaf Spot: warm-cool + high humidity + low VPD
    blight = 15
    if hum > 75:
        blight += int((hum - 75) * 2.2)
    if 16.0 <= temp <= 29.0:
        blight += 20
    if vpd < 0.8:
        blight += 15
    blight = min(100, blight + rain_boost)

    # 2. Powdery Mildew: warm + moderate humidity + shaded/low airflow
    mildew = 10
    if 20.0 <= temp <= 32.0:
        mildew += 25
    if 50.0 <= hum <= 80.0:
        mildew += 25
    if light < 40:
        mildew += 25
    mildew = min(100, mildew)

    # 3. Root Rot / Damping-Off: waterlogged soil + anaerobic VOC spike
    root_rot = 5
    if soil > 75:
        root_rot += int((soil - 75) * 2.5)
    if gas > 1200:
        root_rot += 30
    root_rot = min(100, root_rot + int(rain_boost * 0.6))

    # 4. Sucking Pests (Thrips, Aphids, Mites): hot, dry, high VPD stress
    pests = 10
    if temp > 30.0:
        pests += int((temp - 30.0) * 6)
    if hum < 50.0:
        pests += int((50.0 - hum) * 1.3)
    if vpd > 1.6:
        pests += 25
    pests = min(100, pests)

    def label_for(score: int) -> str:
        """Maps numeric risk percentage to discrete severity tiers."""
        return 'HIGH' if score >= 65 else ('MODERATE' if score >= 35 else 'LOW')

    return {
        'Fungal Blight / Leaf Spot': (blight, label_for(blight)),
        'Powdery Mildew': (mildew, label_for(mildew)),
        'Root Rot / Anaerobic Decay': (root_rot, label_for(root_rot)),
        'Sucking Pests (Aphids/Mites)': (pests, label_for(pests)),
    }


def run_offline_leaf_triage(image_bytes: bytes, crop: str, reading: Optional[Dict[str, Any]]) -> Tuple[str, str]:
    """
    100% Offline Computer-Vision Leaf Triage Fallback (Pillow + NumPy).
    Evaluates RGB/HSV color distributions and texture edges across the leaf
    foreground to flag chlorosis (yellowing), necrotic spotting, powdery
    mildew coatings, or chewing-pest edge irregularity when offline.
    """
    # Normalize uploaded photo to a fixed 256x256 RGB tensor in [0.0, 1.0] for fast CPU processing
    img = Image.open(io.BytesIO(image_bytes)).convert('RGB').resize((256, 256))
    arr = np.asarray(img, dtype=np.float32) / 255.0
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    # Vectorized RGB -> HSV conversion (avoids OpenCV dependency to keep desktop install lightweight)
    cmax = np.maximum(np.maximum(r, g), b)         # Value (V) channel
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin + 1e-6                     # Chroma (epsilon prevents divide-by-zero)
    sat = delta / (cmax + 1e-6)                    # Saturation (S) channel

    # Approximate hue in degrees [0, 360)
    hue = np.zeros_like(cmax)
    mask_r = cmax == r
    mask_g = cmax == g
    mask_b = cmax == b
    hue[mask_r] = (60 * ((g[mask_r] - b[mask_r]) / delta[mask_r])) % 360
    hue[mask_g] = (60 * ((b[mask_g] - r[mask_g]) / delta[mask_g]) + 120) % 360
    hue[mask_b] = (60 * ((r[mask_b] - g[mask_b]) / delta[mask_b]) + 240) % 360

    # Foreground plant tissue mask (excludes neutral bright/dark background)
    fg_mask = (sat > 0.14) & (cmax > 0.10) & (cmax < 0.96)
    fg_pixels = int(np.sum(fg_mask))
    if fg_pixels < 400:
        return (
            'INCONCLUSIVE',
            '### Offline Visual Triage — Low Plant Tissue Contrast\n'
            '- Could not isolate enough leaf pixels from the background.\n'
            '- **Tip:** Retake the photo closer to the leaf against a plain neutral surface in even lighting.',
        )

    # Color-zone classification inside leaf pixels
    healthy_green = fg_mask & (hue >= 68) & (hue <= 165) & (cmax >= 0.22)     # Chlorophyll-rich healthy tissue
    chlorosis_yellow = fg_mask & (hue >= 36) & (hue < 68) & (cmax >= 0.35)    # Yellowing / nutrient deficit / mosaic
    necrotic_brown = fg_mask & ((hue < 36) | (hue > 330)) & (cmax < 0.58)     # Dark brown/reddish necrotic spots
    # Powdery white patches located inside the bounding box of detected foliage
    ys, xs = np.where(fg_mask)
    bbox_mask = np.zeros_like(fg_mask)
    bbox_mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1] = True
    powdery_white = bbox_mask & (~fg_mask) & (cmax > 0.78) & (sat <= 0.14)

    # Compute fractional coverage percentages across isolated leaf area
    pct_green = float(np.sum(healthy_green)) / fg_pixels * 100.0
    pct_yellow = float(np.sum(chlorosis_yellow)) / fg_pixels * 100.0
    pct_brown = float(np.sum(necrotic_brown)) / fg_pixels * 100.0
    pct_white = float(np.sum(powdery_white)) / max(1, int(np.sum(bbox_mask))) * 100.0

    # Simple spatial gradient proxy for perforated/chewed leaf margins
    gray = 0.299 * r + 0.587 * g + 0.114 * b
    grad = np.abs(np.diff(gray, axis=1)).mean() + np.abs(np.diff(gray, axis=0)).mean()

    findings: List[str] = []
    actions: List[str] = []
    severity = 'NOMINAL'

    # Apply empirical lesion thresholds to generate farmer-actionable offline triage findings
    if pct_brown >= 12.0:
        severity = 'HIGH'
        findings.append(f'**Necrotic Brown/Dark Lesions ({pct_brown:.1f}%):** Consistent with Early/Late Blight, Cercospora leaf spot, or severe scorch.')
        actions.append('Isolate heavily spotted leaves, avoid overhead watering, and apply copper oxychloride or biological *Trichoderma* spray.')
    if pct_yellow >= 18.0:
        severity = 'HIGH' if severity == 'HIGH' else 'MODERATE'
        findings.append(f'**Chlorosis / Yellowing ({pct_yellow:.1f}%):** Indicates Nitrogen/Iron deficiency, root waterlogging, or early viral mosaic.')
        actions.append('Check root-zone moisture on the Live Telemetry tab before applying foliar NPK/micronutrients.')
    if pct_white >= 12.0 and pct_green > 25.0:
        severity = 'HIGH' if severity == 'HIGH' else 'MODERATE'
        findings.append(f'**White/Pale Surface Patches ({pct_white:.1f}%):** Potential Powdery Mildew mycelium or sunbleaching.')
        actions.append('Improve canopy spacing/airflow and apply wettable sulphur or neem oil (3 ml/L) in late afternoon.')
    if grad > 0.085 and pct_green < 65.0:
        findings.append('**High Edge Irregularity:** Possible chewing pest damage (caterpillars/beetles); inspect leaf undersides.')
        actions.append('Scout leaf undersides at dusk; apply neem-based antifeedant if larvae are visible.')

    if not findings:
        findings.append(f'**Dominant Healthy Foliage ({pct_green:.1f}% green):** No major necrotic or chlorotic clusters detected.')
        actions.append('Maintain current irrigation and scouting schedule.')

    # Append live ESP32 microclimate snapshot so visual findings can be correlated with sensor state
    env_note = ''
    if reading:
        env_note = (
            f"\n\n**Field Node Context ({crop}):** Temp `{reading['temp']:.1f}°C` | "
            f"RH `{reading['hum']:.0f}%` | VPD `{reading['vpd']:.2f} kPa` | Soil `{reading['soil']}%`"
        )

    report = (
        f'### Offline CV Visual Screening ({crop})\n'
        f'- **Foliage Metrics:** Green `{pct_green:.1f}%` | Yellowing `{pct_yellow:.1f}%` | '
        f'Necrotic Spots `{pct_brown:.1f}%` | Pale/Powdery `{pct_white:.1f}%`\n\n'
        f'**Observed Indicators:**\n' + '\n'.join(f'- {f}' for f in findings) + '\n\n'
        f'**Immediate Field Actions:**\n' + '\n'.join(f'- {a}' for a in actions) +
        env_note +
        '\n\n*Offline heuristic triage active (no internet or API key). Enable Gemini Vision in the Gemini API tab for species-level ID.*'
    )
    return severity, report


async def run_gemini_vision_triage(
    http_client: httpx.AsyncClient,
    api_key: str,
    model_id: str,
    image_bytes: bytes,
    mime_type: str,
    crop: str,
    reading: Optional[Dict[str, Any]],
) -> str:
    """
    Calls the Gemini REST `generateContent` endpoint asynchronously with the
    uploaded leaf image + live ESP32 microclimate context (no extra SDK needed).
    """
    url = f'https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent'
    b64_img = base64.b64encode(image_bytes).decode('utf-8')  # Inline base64 encoding for REST multimodal payload

    # Inject live Field Node sensor readings into the prompt for sensor-grounded visual diagnosis
    sensor_ctx = 'No live sensor packet received yet.'
    if reading:
        sensor_ctx = (
            f"Temperature={reading['temp']:.1f} C, Relative Humidity={reading['hum']:.0f}%, "
            f"VPD={reading['vpd']:.2f} kPa, Soil Moisture={reading['soil']}%, "
            f"Solar Light={reading['light']}%, VOC Gas={reading['gas']} ADC."
        )

    prompt = (
        f'You are an agricultural plant pathology assistant integrated into the NutriNova IoT field hub.\n'
        f'Active crop: {crop}.\n'
        f'Live Field Node microclimate telemetry: {sensor_ctx}\n\n'
        'Analyze the uploaded crop/leaf image and respond in clean, concise Markdown with exactly these 4 sections:\n'
        '1. **Primary Screening & Confidence:** Name the most likely pest, disease, nutrient issue, or state if healthy.\n'
        '2. **Visual & Microclimate Evidence:** Link visible leaf symptoms to the live sensor readings above.\n'
        '3. **Immediate Organic / Low-Impact Actions:** Practical steps the farmer can take today.\n'
        '4. **Prevention & Monitoring:** How to prevent spread based on the microclimate.\n'
        'Keep the response practical, direct, and under 220 words.'
    )

    # Standard Gemini v1beta multimodal request body (text prompt + inline image)
    payload = {
        'contents': [
            {
                'parts': [
                    {'text': prompt},
                    {'inline_data': {'mime_type': mime_type or 'image/jpeg', 'data': b64_img}},
                ]
            }
        ]
    }
    headers = {'x-goog-api-key': api_key, 'Content-Type': 'application/json'}
    resp = await http_client.post(url, json=payload, headers=headers, timeout=25.0)
    resp.raise_for_status()
    data = resp.json()
    # Concatenate all returned text parts from the primary candidate response
    parts = data['candidates'][0]['content']['parts']
    return '\n'.join(p.get('text', '') for p in parts if 'text' in p).strip()


def score_crop_suitability(
    crop_name: str, avg_temp: float, avg_hum: float, avg_soil: float, avg_light: float
) -> Tuple[int, str, str]:
    """Scores a crop 0–100% against recent Field Node microclimate averages."""
    meta = CROP_KNOWLEDGE.get(crop_name, DEFAULT_CROP_KNOWLEDGE)
    t_lo, t_hi = meta['ideal_temp']
    h_lo, h_hi = meta['ideal_hum']
    s_lo, s_hi = meta['ideal_soil']
    l_lo, l_hi = meta['ideal_light']

    # Start at 100% and apply bounded penalties proportional to deviation outside each ideal band
    score = 100
    hints: List[str] = []

    if avg_temp < t_lo:
        score -= min(30, int((t_lo - avg_temp) * 4))
        hints.append(f'Cooler than ideal ({t_lo:.0f}–{t_hi:.0f}°C)')
    elif avg_temp > t_hi:
        score -= min(30, int((avg_temp - t_hi) * 4))
        hints.append(f'Hotter than ideal ({t_lo:.0f}–{t_hi:.0f}°C)')

    if avg_soil < s_lo:
        score -= min(30, int((s_lo - avg_soil) * 1.2))
        hints.append(f'Soil dry (ideal {s_lo}–{s_hi}%)')
    elif avg_soil > s_hi:
        score -= min(25, int((avg_soil - s_hi) * 1.2))
        hints.append(f'Soil overly wet (ideal {s_lo}–{s_hi}%)')

    if avg_hum < h_lo:
        score -= min(20, int((h_lo - avg_hum) * 0.8))
        hints.append('Low air humidity')
    elif avg_hum > h_hi:
        score -= min(20, int((avg_hum - h_hi) * 0.8))
        hints.append('High humidity (fungal watch)')

    if avg_light < l_lo:
        score -= min(20, int((l_lo - avg_light) * 0.6))
        hints.append('Low sunlight exposure')

    score = max(0, score)
    rating = 'Optimal' if score >= 80 else ('Suitable' if score >= 60 else 'Marginal')
    hint_text = '; '.join(hints) if hints else 'All microclimate parameters sit inside ideal envelope.'
    return score, rating, hint_text


# ============================================================================
# 5. PLOTLY VISUALIZATION & SQLITE HELPERS
# ============================================================================
def build_gauge(
    val: float, title: str, r_max: float, t_warn: float, t_crit: float, color: str, reverse: bool = False
) -> go.Figure:
    """
    Constructs a dark-themed Plotly radial gauge with dynamic Green/Amber/Red bands.
    When `reverse=True` (used for Soil Moisture), low values are colored red (drought)
    and high values are green; otherwise high values are red (heat / VOC hazard).
    """
    steps = [
        {'range': [0, t_warn], 'color': '#14532d' if not reverse else '#7f1d1d'},
        {'range': [t_warn, t_crit], 'color': '#713f12'},
        {'range': [t_crit, r_max], 'color': '#7f1d1d' if not reverse else '#14532d'},
    ]
    fig = go.Figure(
        go.Indicator(
            mode='gauge+number',
            value=val,
            title={'text': title, 'font': {'size': 15, 'color': '#e2e8f0'}},
            number={'font': {'color': '#f8fafc', 'size': 30}},
            gauge={
                'axis': {'range': [0, r_max], 'tickcolor': '#94a3b8'},
                'bar': {'color': color},
                'bgcolor': '#1e293b',
                'steps': steps,
                'threshold': {
                    'line': {'color': '#ef4444', 'width': 4},
                    'thickness': 0.75,
                    'value': t_warn if reverse else t_crit,
                },
            },
        )
    )
    fig.update_layout(
        height=225,
        margin=dict(l=18, r=18, t=42, b=10),
        paper_bgcolor='rgba(0,0,0,0)',
        font={'color': '#e2e8f0'},
    )
    return fig


def build_trend_figure(df: pd.DataFrame) -> go.Figure:
    """
    Builds a dual Y-axis Plotly time-series chart from SQLite history:
      - Primary (left) Y-axis  : Soil (%), Temp (°C), and Light (%) on 0–100 scale
      - Secondary (right) Y-axis: MQ-135 VOC Gas (0–4095 raw 12-bit ADC scale)
    """
    fig = make_subplots(specs=[[{'secondary_y': True}]])
    if not df.empty:
        # SQLite queries newest-first (DESC); reverse row order so chart flows chronologically left-to-right
        df_plot = df.iloc[::-1]
        fig.add_trace(go.Scatter(x=df_plot['timestamp'], y=df_plot['soil'], name='Soil (%)', line=dict(color='#38bdf8', width=2)), secondary_y=False)
        fig.add_trace(go.Scatter(x=df_plot['timestamp'], y=df_plot['temp'], name='Temp (°C)', line=dict(color='#fb923c', width=2)), secondary_y=False)
        fig.add_trace(go.Scatter(x=df_plot['timestamp'], y=df_plot['light'], name='Light (%)', line=dict(color='#facc15', dash='dash')), secondary_y=False)
        fig.add_trace(go.Scatter(x=df_plot['timestamp'], y=df_plot['gas'], name='Gas (ADC)', line=dict(color='#fb7185', dash='dot')), secondary_y=True)

    fig.update_layout(
        height=310,
        margin=dict(l=12, r=12, t=38, b=12),
        template='plotly_dark',
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(15,23,42,0.55)',
        title='SQL Database Multi-Sensor Telemetry Trends (Last 100 LoRa Packets)',
        legend=dict(orientation='h', yanchor='bottom', y=1.02, xanchor='right', x=1),
    )
    fig.update_yaxes(title_text='Soil (%) / Temp (°C) / Light (%)', secondary_y=False)
    fig.update_yaxes(title_text='VOC Gas (ADC)', secondary_y=True)
    return fig


def fetch_recent_df(limit: int = 100) -> pd.DataFrame:
    """Queries the latest `limit` telemetry records from SQLite (newest first) with SQLite rowid as Quasar key."""
    if db_conn is None:
        return pd.DataFrame()
    return pd.read_sql_query(
        f'SELECT rowid AS id, timestamp, temp, hum, gas, soil, light, vpd, rssi, status, risk '
        f'FROM telemetry ORDER BY rowid DESC LIMIT {int(limit)}',
        db_conn,
    )


async def send_telegram_alert(http_client: httpx.AsyncClient, bot_token: str, chat_id: str, message: str) -> None:
    """Dispatches a non-blocking Telegram Bot push alert; silently ignored if offline or unconfigured."""
    if not bot_token or not chat_id:
        return
    url = f'https://api.telegram.org/bot{bot_token}/sendMessage'
    payload = {'chat_id': chat_id, 'text': '🚨 *NutriNova LoRa-WiFi Alert* 🚨\n\n' + message, 'parse_mode': 'Markdown'}
    try:
        await http_client.post(url, json=payload, timeout=3.0)
    except Exception:
        pass  # Never interrupt local monitoring if internet is unavailable


# ============================================================================
# 6. EVENT-DRIVEN NICEGUI DESKTOP APPLICATION (4 TABS, ZERO RERUNS)
# ============================================================================
@ui.page('/')
def dashboard_page(client: Client) -> None:
    """
    Constructs the entire Vue/Quasar UI tree ONCE per desktop session.
    All live telemetry updates mutate existing element properties over WebSockets,
    avoiding full-page reruns, scroll jumps, or screen dimming.
    """
    ui.dark_mode(True)
    ui.colors(primary='#10b981', secondary='#0ea5e9', accent='#f59e0b', dark='#0f172a')

    # Per-window reactive state dictionary (mutated in place over WebSockets)
    state: Dict[str, Any] = {
        'is_running': False,                                           # True while 1 Hz gateway polling is active
        'gateway_host': load_setting('gateway_host', 'nutrinova-gw.local'),  # Base Station IP or mDNS hostname
        'poll_interval': 1.0,                                          # HTTP polling cadence in seconds
        'last_packet_id': -1,                                          # Deduplicates identical gateway responses
        'last_alert_time': 0.0,                                        # Epoch tracker for 5-min Telegram cooldown
        'buzzer_muted': False,                                         # Confirmed hardware mute state from Field Node
        'mute_pending': False,                                         # True while LoRa downlink awaits ACK
        'wifi_mode': 'UNKNOWN',                                        # Base Station mode ('AP' SoftAP vs 'STA' Router)
        'selected_crop': 'Groundnuts',                                 # Currently active agronomic profile
        'crop_profiles': {                                             # Mutable threshold profiles (supports CRUD)
            'Groundnuts': {'temp_limit': 35.0, 'soil_dry': 25, 'soil_wet': 85, 'gas': 1500},
            'Tomatoes': {'temp_limit': 32.0, 'soil_dry': 40, 'soil_wet': 80, 'gas': 1200},
            'Millets': {'temp_limit': 38.0, 'soil_dry': 15, 'soil_wet': 90, 'gas': 1800},
        },
        'tg_token': '',
        'tg_chat_id': '',
        'latest_reading': None,                                        # Cached latest sensor dict for cross-tab reuse
        # Gemini API Hub settings (loaded from SQLite)
        'gemini_key': load_setting('gemini_key', ''),
        'gemini_model': load_setting('gemini_model', GEMINI_MODELS[0]),
        'force_offline': False,                                        # Demo switch to force offline Pillow CV fallback
        # Regional weather state (Open-Meteo, defaults to Bengaluru)
        'lat': float(load_setting('lat', '12.90')),
        'lon': float(load_setting('lon', '77.58')),
        'rain_prob': None,                                             # 3-day peak rain probability (%) if online
        'weather_summary': 'Click Refresh Regional Weather (requires internet / Router mode).',
        # Uploaded leaf image buffer for Pest & Disease Triage
        'leaf_bytes': None,
        'leaf_mime': 'image/jpeg',
        'leaf_filename': '',
    }

    # Persistent async HTTP connection pool reused across polling, mute commands, Gemini, and Open-Meteo
    http_client = httpx.AsyncClient(timeout=3.0)

    def current_profile() -> Dict[str, Any]:
        """Returns the threshold dictionary for the currently selected crop."""
        return state['crop_profiles'][state['selected_crop']]

    def make_kpi_card(title: str, icon: str, accent_class: str) -> Tuple[ui.label, ui.badge]:
        """Factory helper creating a standardized KPI card; returns (value_label, status_badge) handles."""
        with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-4 shadow-md'):
            with ui.row().classes('w-full items-center justify-between no-wrap'):
                ui.label(title).classes('text-xs uppercase tracking-wider text-slate-400 font-semibold')
                ui.icon(icon).classes(f'text-xl {accent_class}')
            val_lbl = ui.label('--').classes('text-2xl font-bold text-slate-100 mt-1')
            badge = ui.badge('Standby', color='grey-8').classes('mt-2 text-xs')
        return val_lbl, badge

    # --- REMOTE BUZZER MUTE / UNMUTE COMMAND HANDLER ---
    async def toggle_remote_mute() -> None:
        """
        Sends an async HTTP command to the Base Station (`/api/mute?state=1|0`),
        which relays `CMD:MUTE` / `CMD:UNMUTE` over 433 MHz LoRa to the Field Node.
        """
        target_mute = not state['buzzer_muted']
        url = f"http://{state['gateway_host']}/api/mute?state={'1' if target_mute else '0'}"
        try:
            resp = await http_client.post(url, timeout=2.5)
            resp.raise_for_status()
            # Show pending spinner state until next Field Node packet confirms `buzzer_muted`
            state['mute_pending'] = True
            update_mute_buttons()
            ui.notify(
                f"Queued remote {'MUTE' if target_mute else 'UNMUTE'} command via 433 MHz LoRa...",
                type='info',
            )
        except Exception:
            ui.notify(
                f"Could not reach Base Station at {state['gateway_host']}. Check Wi-Fi link first.",
                type='negative',
            )

    def update_mute_buttons() -> None:
        """Keeps both header and telemetry-bar Remote Mute buttons synced to hardware state."""
        if state['mute_pending']:
            text, icon, color = 'Syncing LoRa Mute...', 'sync', 'warning'
        elif state['buzzer_muted']:
            text, icon, color = 'Buzzer Muted (Unmute)', 'volume_off', 'amber-8'
        else:
            text, icon, color = 'Mute Field Buzzer', 'notifications_off', 'negative'

        for btn in (header_mute_btn, panel_mute_btn):
            btn.set_text(text)
            btn.props(f'icon={icon} color={color}')

    # --- TOP HEADER BAR (GLOBAL TABS + DEDICATED REMOTE MUTE BUTTON) ---
    with ui.header(elevated=True).classes('bg-slate-950 border-b border-slate-800 px-5 py-2 items-center justify-between'):
        with ui.row().classes('items-center gap-3'):
            drawer_btn = ui.button(icon='menu').props('flat round dense color=white')
            ui.icon('eco', color='positive').classes('text-3xl')
            with ui.column().classes('gap-0'):
                ui.label('NutriNova: Edge-AI Autonomous Monitor').classes('text-lg font-bold text-white leading-tight')
                subtitle_lbl = ui.label(
                    f"Crop: {state['selected_crop']} | Gateway: {state['gateway_host']}"
                ).classes('text-xs text-slate-400')

        with ui.row().classes('items-center gap-2'):
            # Dedicated Remote Buzzer Mute Button accessible from every tab
            header_mute_btn = ui.button(
                'Mute Field Buzzer', icon='notifications_off', color='negative', on_click=toggle_remote_mute
            ).props('dense unelevated').classes('px-3')
            # Live chips showing Base Station Wi-Fi mode (AP/STA) and overall link health
            wifi_mode_chip = ui.badge('MODE: --', color='slate-7').classes('px-2 py-1 text-xs font-semibold')
            live_chip = ui.badge('OFFLINE', color='grey-8').classes('px-3 py-1 text-xs font-bold tracking-wider')

    # --- LEFT CONFIGURATION DRAWER (GATEWAY, CROP PROFILES, TELEGRAM) ---
    with ui.left_drawer(value=True, bordered=True).classes('bg-slate-900/95 p-4 w-80') as drawer:
        drawer_btn.on_click(drawer.toggle)

        ui.label('Base Station Wi-Fi Link').classes('text-sm font-bold text-emerald-400 uppercase tracking-wide')
        gw_input = ui.input(
            label='Gateway IP or Hostname',
            value=state['gateway_host'],
            placeholder='192.168.4.1 (SoftAP) or nutrinova-gw.local',
        ).props('outlined dense dark').classes('w-full mt-1')

        def on_gw_change(e: Any) -> None:
            """Sanitizes user-entered gateway host/IP and saves it to SQLite."""
            val = str(e.value or '').strip().replace('http://', '').rstrip('/')
            state['gateway_host'] = val
            save_setting('gateway_host', val)
            subtitle_lbl.set_text(f"Crop: {state['selected_crop']} | Gateway: {state['gateway_host']}")

        gw_input.on_value_change(on_gw_change)

        with ui.row().classes('w-full gap-2 mt-2'):
            start_btn = ui.button('Start Link', icon='play_arrow', color='positive').classes('flex-1')
            stop_btn = ui.button('Stop', icon='stop', color='negative').props('outline').classes('flex-1')

        # Quick IP presets for Router vs SoftAP hardware button switch
        with ui.row().classes('w-full gap-2 mt-2'):
            def set_host(h: str) -> None:
                gw_input.value = h
                on_gw_change(type('E', (), {'value': h})())

            ui.button('SoftAP IP', on_click=lambda: set_host('192.168.4.1')).props('flat dense size=sm color=info').classes('flex-1')
            ui.button('mDNS Host', on_click=lambda: set_host('nutrinova-gw.local')).props('flat dense size=sm color=info').classes('flex-1')

        ui.separator().classes('my-4 bg-slate-700')

        # Dynamic Crop Profile Selector + Add/Delete Manager
        ui.label('Dynamic Crop Profile').classes('text-sm font-bold text-emerald-400 uppercase tracking-wide')
        crop_select = ui.select(
            options=list(state['crop_profiles'].keys()),
            value=state['selected_crop'],
            label='Active Crop Type',
        ).props('outlined dense dark').classes('w-full mt-1')

        with ui.expansion('Manage Crop Profiles', icon='tune').classes('w-full mt-2 bg-slate-800/60 rounded-lg'):
            ui.label('Add New Crop').classes('text-xs font-bold text-slate-300 mt-1')
            new_name = ui.input('Crop Name (e.g., Spinach)').props('outlined dense dark').classes('w-full')
            new_temp = ui.number('Max Temp (°C)', value=30.0, step=1.0).props('outlined dense dark').classes('w-full')
            new_dry = ui.number('Soil Dry Alert (%)', value=30, step=1).props('outlined dense dark').classes('w-full')
            new_wet = ui.number('Soil Waterlog Alert (%)', value=80, step=1).props('outlined dense dark').classes('w-full')
            new_gas = ui.number('VOC Spoilage Alert (ADC)', value=1200, step=50).props('outlined dense dark').classes('w-full')

            def add_crop() -> None:
                """Validates and registers a new custom crop threshold profile at runtime."""
                name = (new_name.value or '').strip()
                if not name:
                    ui.notify('Enter a crop name first.', type='warning')
                    return
                if name in state['crop_profiles']:
                    ui.notify(f'"{name}" already exists.', type='negative')
                    return
                state['crop_profiles'][name] = {
                    'temp_limit': float(new_temp.value),
                    'soil_dry': int(new_dry.value),
                    'soil_wet': int(new_wet.value),
                    'gas': int(new_gas.value),
                }
                names = list(state['crop_profiles'].keys())
                crop_select.options = names
                del_select.options = names
                crop_select.value = name
                crop_select.update()
                del_select.update()
                new_name.value = ''
                refresh_planner_ui()
                ui.notify(f'Added crop profile: {name}', type='positive')

            ui.button('Save Crop', icon='add', on_click=add_crop, color='positive').classes('w-full mt-2')
            ui.separator().classes('my-3 bg-slate-700')
            del_select = ui.select(
                options=list(state['crop_profiles'].keys()),
                value=state['selected_crop'],
                label='Select to Remove',
            ).props('outlined dense dark').classes('w-full')

            def delete_crop() -> None:
                """Deletes a crop profile while guaranteeing at least one profile always remains."""
                target = del_select.value
                if len(state['crop_profiles']) <= 1:
                    ui.notify('Cannot delete the last remaining crop profile.', type='negative')
                    return
                if target in state['crop_profiles']:
                    del state['crop_profiles'][target]
                    names = list(state['crop_profiles'].keys())
                    crop_select.options = names
                    del_select.options = names
                    if state['selected_crop'] not in state['crop_profiles']:
                        state['selected_crop'] = names[0]
                    crop_select.value = state['selected_crop']
                    del_select.value = names[0]
                    crop_select.update()
                    del_select.update()
                    refresh_planner_ui()
                    ui.notify(f'Deleted crop profile: {target}', type='info')

            ui.button('Delete Selected', icon='delete', on_click=delete_crop, color='negative').props('outline').classes('w-full mt-2')

        ui.separator().classes('my-4 bg-slate-700')

        # Optional Telegram Alerts
        ui.label('Telegram Notifications').classes('text-sm font-bold text-emerald-400 uppercase tracking-wide')
        tg_tok_in = ui.input('Bot Token (Optional)', password=True, password_toggle_button=True).props('outlined dense dark').classes('w-full mt-1')
        tg_cid_in = ui.input('Chat ID (Optional)').props('outlined dense dark').classes('w-full mt-1')
        tg_tok_in.on_value_change(lambda e: state.__setitem__('tg_token', str(e.value or '').strip()))
        tg_cid_in.on_value_change(lambda e: state.__setitem__('tg_chat_id', str(e.value or '').strip()))

        ui.separator().classes('my-4 bg-slate-700')
        ui.label('Base Station Button (GPIO 26): toggles Router/Hotspot <-> SoftAP. Field Node Button 1: Start/Stop TX.').classes('text-xs text-slate-400')

        def clear_db() -> None:
            """Clears historical rows from SQLite `telemetry` without deleting saved API keys or crop plans."""
            if db_conn is not None:
                db_conn.execute('DELETE FROM telemetry')
                db_conn.commit()
            log_table.rows = []
            log_table.update()
            trend_plot.update_figure(build_trend_figure(pd.DataFrame()))
            ui.notify('SQLite telemetry database cleared.', type='info')

        ui.button('Clear Telemetry DB', icon='delete_sweep', on_click=clear_db, color='warning').props('outline').classes('w-full mt-3')

    # ========================================================================
    # MAIN 4-TAB CONTENT SHELL (KEEP-ALIVE PRESERVES LIVE CHARTS ACROSS TABS)
    # ========================================================================
    with ui.column().classes('w-full max-w-[1600px] mx-auto px-5 py-3 gap-3'):
        with ui.tabs().classes('w-full bg-slate-900 rounded-xl border border-slate-800') as tabs:
            tab_live = ui.tab('Live Telemetry', icon='sensors')
            tab_triage = ui.tab('Pest & Disease Triage', icon='bug_report')
            tab_planner = ui.tab('Input & Crop Planner', icon='calendar_month')
            tab_gemini = ui.tab('Gemini API Hub', icon='auto_awesome')

        # `keep-alive` prevents Quasar from unmounting Plotly canvases when switching tabs
        with ui.tab_panels(tabs, value=tab_live).props('animated keep-alive').classes('w-full bg-transparent'):
            # ================================================================
            # TAB 1: LIVE TELEMETRY & REMOTE BUZZER CONTROL
            # ================================================================
            with ui.tab_panel(tab_live).classes('p-0 flex flex-col gap-4'):
                # Connection Status + Dedicated Remote Mute Action Bar
                with ui.card().classes('w-full bg-slate-900 border border-slate-700 rounded-xl px-4 py-3'):
                    with ui.row().classes('w-full items-center justify-between gap-3'):
                        with ui.row().classes('items-center gap-3'):
                            conn_icon = ui.icon('wifi', color='info').classes('text-2xl')
                            conn_lbl = ui.label('Enter your Base Station IP (or nutrinova-gw.local) and click Start Link.').classes('text-sm text-slate-200 font-medium')
                        panel_mute_btn = ui.button(
                            'Mute Field Buzzer', icon='notifications_off', color='negative', on_click=toggle_remote_mute
                        ).props('unelevated')

                # 8 Real-Time KPI Cards (2 rows x 4 columns)
                with ui.grid(columns=4).classes('w-full gap-4'):
                    lbl_soil, bdg_soil = make_kpi_card('Soil Moisture', 'water_drop', 'text-sky-400')
                    lbl_temp, bdg_temp = make_kpi_card('Canopy Temp', 'thermostat', 'text-orange-400')
                    lbl_hum, bdg_hum = make_kpi_card('Rel. Humidity', 'humidity_percentage', 'text-cyan-400')
                    lbl_light, bdg_light = make_kpi_card('Solar Light (LM393)', 'wb_sunny', 'text-yellow-400')

                with ui.grid(columns=4).classes('w-full gap-4'):
                    lbl_vpd, bdg_vpd = make_kpi_card('VPD Index', 'air', 'text-indigo-400')
                    lbl_gas, bdg_gas = make_kpi_card('Gas (VOC)', 'science', 'text-rose-400')
                    lbl_ai, bdg_ai = make_kpi_card('AI Stress Risk', 'psychology', 'text-emerald-400')
                    lbl_rssi, bdg_rssi = make_kpi_card('LoRa Signal', 'cell_tower', 'text-violet-400')

                # Agronomic Advisory Banner (color-coded dynamically: green=Nominal, amber=Moderate, red=High/Critical)
                with ui.card().classes('w-full bg-emerald-950/60 border border-emerald-700/70 rounded-xl px-4 py-3') as adv_card:
                    with ui.row().classes('items-center gap-3'):
                        adv_icon = ui.icon('check_circle', color='positive').classes('text-2xl')
                        adv_lbl = ui.label('Waiting for live Field Node telemetry...').classes('text-sm font-semibold text-emerald-100')

                # 3 Live Plotly Radial Gauges (thresholds synced to active crop profile)
                p0 = current_profile()
                with ui.grid(columns=3).classes('w-full gap-4'):
                    with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-2'):
                        gauge_soil = ui.plotly(build_gauge(0, 'Soil Moisture (%)', 100, p0['soil_dry'], p0['soil_wet'], '#38bdf8', reverse=True)).classes('w-full')
                    with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-2'):
                        gauge_temp = ui.plotly(build_gauge(0, 'Temperature (°C)', 50, 30, p0['temp_limit'], '#fb923c')).classes('w-full')
                    with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-2'):
                        gauge_gas = ui.plotly(build_gauge(0, 'VOC Gases (ADC)', 4095, p0['gas'] - 300, p0['gas'], '#fb7185')).classes('w-full')

                # Historical Multi-Sensor Trendline
                with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-3'):
                    trend_plot = ui.plotly(build_trend_figure(pd.DataFrame())).classes('w-full')

                # SQLite Log Table & Universal CSV Export
                table_columns: List[Dict[str, Any]] = [
                    {'name': 'timestamp', 'label': 'Time', 'field': 'timestamp', 'align': 'left'},
                    {'name': 'soil', 'label': 'Soil (%)', 'field': 'soil', 'align': 'right'},
                    {'name': 'temp', 'label': 'Temp (°C)', 'field': 'temp', 'align': 'right'},
                    {'name': 'hum', 'label': 'Hum (%)', 'field': 'hum', 'align': 'right'},
                    {'name': 'light', 'label': 'Light (%)', 'field': 'light', 'align': 'right'},
                    {'name': 'gas', 'label': 'Gas (ADC)', 'field': 'gas', 'align': 'right'},
                    {'name': 'vpd', 'label': 'VPD (kPa)', 'field': 'vpd', 'align': 'right'},
                    {'name': 'rssi', 'label': 'RSSI (dBm)', 'field': 'rssi', 'align': 'right'},
                    {'name': 'status', 'label': 'Status', 'field': 'status', 'align': 'left'},
                    {'name': 'risk', 'label': 'Risk', 'field': 'risk', 'align': 'center'},
                ]

                with ui.expansion('SQLite Telemetry Log & CSV Export', icon='table_chart').classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl'):
                    def export_csv() -> None:
                        """Serializes up to 10,000 SQLite telemetry records to a timestamped CSV download."""
                        df_all = fetch_recent_df(limit=10000)
                        if df_all.empty:
                            ui.notify('No telemetry records to export yet.', type='warning')
                            return
                        csv_text = df_all.drop(columns=['id'], errors='ignore').to_csv(index=False)
                        fname = f"nutrinova_lora_log_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
                        # Byte-download signature works across NiceGUI 1.4.x and 2.x/3.x
                        ui.download(csv_text.encode('utf-8'), filename=fname, media_type='text/csv')
                        ui.notify(f'Exported {len(df_all)} rows to {fname}', type='positive')

                    with ui.row().classes('w-full justify-end mb-2'):
                        ui.button('Download CSV Log', icon='download', on_click=export_csv, color='primary')

                    log_table = ui.table(
                        columns=table_columns, rows=[], row_key='id', pagination={'rowsPerPage': 10}
                    ).props('dense flat bordered dark').classes('w-full')

            # ================================================================
            # TAB 2: PEST & DISEASE TRIAGE (HYBRID VISION + REGIONAL RISK)
            # ================================================================
            with ui.tab_panel(tab_triage).classes('p-0 flex flex-col gap-4'):
                with ui.grid(columns=2).classes('w-full gap-4'):
                    # Left Card: Image Upload & Hybrid Screening
                    with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-5 flex flex-col gap-3'):
                        with ui.row().classes('w-full items-center justify-between'):
                            ui.label('Leaf & Crop Image Screening').classes('text-base font-bold text-emerald-400')
                            triage_engine_badge = ui.badge('READY', color='grey-8')

                        ui.label('Upload a leaf or produce photo. Uses Gemini Vision API when online and configured, or automatically falls back to the offline Pillow/NumPy visual screener.').classes('text-xs text-slate-400')

                        async def on_leaf_upload(e: Any) -> None:
                            """Buffers uploaded leaf image bytes in session state and renders a Base64 preview."""
                            # Compatible with both NiceGUI 2.x (`e.content`) and 3.x (`e.file`)
                            if hasattr(e, 'file') and e.file is not None:
                                raw = await e.file.read()
                                fname = getattr(e.file, 'name', 'leaf.jpg')
                                mime = getattr(e.file, 'content_type', 'image/jpeg') or 'image/jpeg'
                            else:
                                raw = e.content.read()
                                fname = getattr(e, 'name', 'leaf.jpg')
                                mime = getattr(e, 'type', 'image/jpeg') or 'image/jpeg'

                            state['leaf_bytes'] = raw
                            state['leaf_mime'] = mime
                            state['leaf_filename'] = fname
                            b64 = base64.b64encode(raw).decode('utf-8')
                            leaf_preview.set_source(f'data:{mime};base64,{b64}')
                            leaf_preview.set_visibility(True)
                            ui.notify(f'Loaded {fname} ({len(raw) // 1024} KB)', type='positive')

                        ui.upload(
                            label='Drop or Select Leaf Photo (JPG/PNG)',
                            auto_upload=True,
                            on_upload=on_leaf_upload,
                        ).props('accept="image/*" flat bordered dark color=emerald').classes('w-full')

                        leaf_preview = ui.image().classes('w-full max-h-60 object-contain rounded-lg border border-slate-700 bg-slate-950')
                        leaf_preview.set_visibility(False)

                        async def run_hybrid_triage() -> None:
                            """
                            Hybrid AI dispatcher:
                              1. Attempts Gemini Vision REST API if API key is present and Force Offline is OFF.
                              2. Automatically falls back to offline Pillow/NumPy HSV CV on any network/API error.
                            """
                            if not state['leaf_bytes']:
                                ui.notify('Upload a leaf photo first.', type='warning')
                                return

                            triage_btn.disable()
                            triage_md.set_content('_Running hybrid leaf analysis..._')
                            use_cloud = bool(state['gemini_key']) and not state['force_offline']

                            if use_cloud:
                                try:
                                    triage_engine_badge.set_text(f"GEMINI ({state['gemini_model']})")
                                    triage_engine_badge.props('color=primary')
                                    result = await run_gemini_vision_triage(
                                        http_client,
                                        state['gemini_key'],
                                        state['gemini_model'],
                                        state['leaf_bytes'],
                                        state['leaf_mime'],
                                        state['selected_crop'],
                                        state['latest_reading'],
                                    )
                                    triage_md.set_content(result)
                                    triage_btn.enable()
                                    return
                                except Exception as ex:
                                    ui.notify(f'Gemini Vision unavailable ({type(ex).__name__}); falling back to offline CV.', type='warning')

                            # Automatic Offline Pillow/NumPy Fallback
                            sev, report = run_offline_leaf_triage(
                                state['leaf_bytes'], state['selected_crop'], state['latest_reading']
                            )
                            triage_engine_badge.set_text(f'OFFLINE CV FALLBACK ({sev})')
                            triage_engine_badge.props(
                                f"color={'negative' if sev == 'HIGH' else ('warning' if sev == 'MODERATE' else 'info')}"
                            )
                            triage_md.set_content(report)
                            triage_btn.enable()

                        triage_btn = ui.button(
                            'Run Hybrid Pest & Disease Screening',
                            icon='biotech',
                            color='primary',
                            on_click=run_hybrid_triage,
                        ).classes('w-full')

                        triage_md = ui.markdown('_Upload a leaf photo and click Run Screening to see results._').classes('text-sm text-slate-200 bg-slate-950/70 p-4 rounded-lg border border-slate-800')

                    # Right Card: Live Microclimate & Regional Disease-Risk Indicators
                    with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-5 flex flex-col gap-4'):
                        ui.label('Regional & Microclimate Disease-Risk Indicators').classes('text-base font-bold text-emerald-400')
                        ui.label('Combines live ESP32 canopy/soil readings (100% offline) with 3-day Open-Meteo regional rain forecasts when internet is available.').classes('text-xs text-slate-400')

                        # Regional Weather Coordinate Bar
                        with ui.row().classes('w-full items-end gap-2'):
                            lat_in = ui.number('Latitude', value=state['lat'], format='%.2f').props('outlined dense dark').classes('flex-1')
                            lon_in = ui.number('Longitude', value=state['lon'], format='%.2f').props('outlined dense dark').classes('flex-1')

                            async def refresh_regional_weather() -> None:
                                """Fetches free keyless 3-day weather & rain probability from Open-Meteo API."""
                                state['lat'] = float(lat_in.value or 12.90)
                                state['lon'] = float(lon_in.value or 77.58)
                                save_setting('lat', str(state['lat']))
                                save_setting('lon', str(state['lon']))
                                url = (
                                    f"https://api.open-meteo.com/v1/forecast?latitude={state['lat']}&longitude={state['lon']}"
                                    "&current=temperature_2m,relative_humidity_2m,precipitation"
                                    "&daily=precipitation_probability_max,temperature_2m_max,temperature_2m_min"
                                    "&forecast_days=3&timezone=auto"
                                )
                                try:
                                    r = await http_client.get(url, timeout=5.0)
                                    r.raise_for_status()
                                    w = r.json()
                                    cur = w.get('current', {})
                                    daily = w.get('daily', {})
                                    rain_max = int(max(daily.get('precipitation_probability_max', [0]) or [0]))
                                    state['rain_prob'] = rain_max
                                    state['weather_summary'] = (
                                        f"Regional Outdoor: {cur.get('temperature_2m', '--')}°C | "
                                        f"RH {cur.get('relative_humidity_2m', '--')}% | "
                                        f"3-Day Peak Rain Prob: {rain_max}%"
                                    )
                                    weather_lbl.set_text(state['weather_summary'])
                                    weather_badge.set_text('OPEN-METEO ONLINE')
                                    weather_badge.props('color=positive')
                                    refresh_disease_risk_ui()
                                    refresh_planner_ui()
                                except Exception:
                                    # Graceful offline degradation (e.g., when Base Station is in SoftAP mode)
                                    state['rain_prob'] = None
                                    weather_lbl.set_text('Offline (SoftAP / No Internet) — using local Field Node microclimate risk only.')
                                    weather_badge.set_text('OFFLINE MODE')
                                    weather_badge.props('color=warning')
                                    refresh_disease_risk_ui()

                            ui.button('Fetch Weather', icon='cloud_sync', on_click=refresh_regional_weather, color='secondary')

                        with ui.row().classes('w-full items-center justify-between bg-slate-950/70 p-3 rounded-lg border border-slate-800'):
                            weather_lbl = ui.label(state['weather_summary']).classes('text-xs text-slate-300')
                            weather_badge = ui.badge('LOCAL ONLY', color='grey-7')

                        # 4 Dynamic Epidemiological Risk Bars
                        risk_widgets: Dict[str, Tuple[ui.linear_progress, ui.badge]] = {}
                        for risk_name in (
                            'Fungal Blight / Leaf Spot',
                            'Powdery Mildew',
                            'Root Rot / Anaerobic Decay',
                            'Sucking Pests (Aphids/Mites)',
                        ):
                            with ui.column().classes('w-full gap-1'):
                                with ui.row().classes('w-full justify-between items-center'):
                                    ui.label(risk_name).classes('text-sm font-semibold text-slate-200')
                                    rb = ui.badge('LOW (0%)', color='positive')
                                rp = ui.linear_progress(value=0.0, show_value=False).props('rounded size=10px color=positive')
                                risk_widgets[risk_name] = (rp, rb)

                        def refresh_disease_risk_ui() -> None:
                            """Recomputes and patches the 4 disease/pest risk progress bars from latest telemetry."""
                            r = state['latest_reading'] or {
                                'temp': 26.0, 'hum': 60.0, 'soil': 55, 'gas': 500, 'vpd': 1.1, 'light': 65
                            }
                            scores = compute_disease_risks(
                                r['temp'], r['hum'], r['soil'], r['gas'], r['vpd'], r['light'], state['rain_prob']
                            )
                            for name, (pct, lvl) in scores.items():
                                rp, rb = risk_widgets[name]
                                col = 'negative' if lvl == 'HIGH' else ('warning' if lvl == 'MODERATE' else 'positive')
                                rp.set_value(pct / 100.0)
                                rp.props(f'rounded size=10px color={col}')
                                rb.set_text(f'{lvl} ({pct}%)')
                                rb.props(f'color={col}')

            # ================================================================
            # TAB 3: INPUT & CROP PLANNER (SOWING, FERTILIZER, SUITABILITY)
            # ================================================================
            with ui.tab_panel(tab_planner).classes('p-0 flex flex-col gap-4'):
                with ui.grid(columns=2).classes('w-full gap-4'):
                    # Left: Sowing / Harvest Window & Stage-Based Fertilizer Checklist
                    with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-5 flex flex-col gap-3'):
                        planner_title = ui.label('Crop Schedule & Fertilizer Planner').classes('text-base font-bold text-emerald-400')
                        season_lbl = ui.label('').classes('text-xs text-slate-300')

                        with ui.row().classes('w-full items-end gap-3'):
                            sowing_in = ui.input(
                                label='Sowing / Transplant Date (YYYY-MM-DD)',
                                value=load_sowing_date(state['selected_crop']),
                            ).props('outlined dense dark').classes('flex-1')

                            def save_sowing() -> None:
                                """Validates ISO date string, saves to SQLite, and recalculates DAS & due dates."""
                                txt = (sowing_in.value or '').strip()
                                try:
                                    date.fromisoformat(txt)
                                except ValueError:
                                    ui.notify('Use YYYY-MM-DD format (e.g. 2026-11-20).', type='negative')
                                    return
                                save_sowing_date(state['selected_crop'], txt)
                                refresh_planner_ui()
                                ui.notify('Sowing date saved to SQLite.', type='positive')

                            ui.button('Update Date', icon='event', on_click=save_sowing, color='primary')

                        stage_summary_lbl = ui.label('').classes('text-sm font-semibold text-sky-300')
                        stage_progress = ui.linear_progress(value=0.0, show_value=False).props('rounded size=12px color=primary')
                        guardrail_lbl = ui.label('').classes('text-xs p-3 rounded-lg bg-slate-950/80 border border-slate-800 text-amber-300')

                        ui.separator().classes('bg-slate-800')
                        ui.label('Stage-Based Fertilizer & Input Checklist').classes('text-sm font-bold text-slate-200')
                        checklist_box = ui.column().classes('w-full gap-2')

                    # Right: Soil & Weather Crop Suitability Matrix
                    with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-5 flex flex-col gap-3'):
                        ui.label('Soil & Microclimate Crop Suitability Hints').classes('text-base font-bold text-emerald-400')
                        ui.label('Scores every configured crop (0–100%) using recent SQLite Field Node averages so you can pick the best-suited crop for current soil and climate conditions.').classes('text-xs text-slate-400')
                        suitability_basis_lbl = ui.label('').classes('text-xs text-slate-300 bg-slate-950/70 p-2 rounded border border-slate-800')
                        suitability_box = ui.column().classes('w-full gap-3')

                def refresh_planner_ui() -> None:
                    """Recomputes DAS, phenological growth stage, sensor guardrails, checklist, and suitability cards."""
                    crop = state['selected_crop']
                    meta = CROP_KNOWLEDGE.get(crop, DEFAULT_CROP_KNOWLEDGE)
                    planner_title.set_text(f'{crop} — Sowing, Harvest & Input Schedule')
                    season_lbl.set_text(f"Recommended Windows: {meta['seasons']} | Typical Duration: {meta['duration_days']} days")

                    # Load persisted sowing date and compute Days After Sowing (DAS) + projected harvest
                    saved_dt_str = load_sowing_date(crop)
                    if sowing_in.value != saved_dt_str:
                        sowing_in.value = saved_dt_str
                    try:
                        sow_dt = date.fromisoformat(saved_dt_str)
                    except ValueError:
                        sow_dt = date.today() - timedelta(days=20)

                    das = max(0, (date.today() - sow_dt).days)
                    harvest_dt = sow_dt + timedelta(days=meta['duration_days'])
                    pct_done = min(1.0, das / float(meta['duration_days']))

                    # Map current DAS to the active phenological growth stage
                    stage_name = meta['stages'][-1][2]
                    for d0, d1, sname in meta['stages']:
                        if d0 <= das <= d1:
                            stage_name = sname
                            break

                    stage_summary_lbl.set_text(
                        f'Day {das} After Sowing (DAS) | Stage: {stage_name} | Est. Harvest: {harvest_dt.isoformat()}'
                    )
                    stage_progress.set_value(pct_done)

                    # Live Sensor Guardrails for Fertilizer / Spray Applications
                    r = state['latest_reading']
                    guard_notes: List[str] = []
                    if r:
                        prof = current_profile()
                        if r['soil'] < prof['soil_dry']:
                            guard_notes.append('Delay granular fertilizer top-dressing until soil moisture exceeds dry limit.')
                        if r['soil'] > prof['soil_wet']:
                            guard_notes.append('Hold irrigation and liquid fertigation: soil is currently waterlogged.')
                        if r['temp'] > prof['temp_limit'] and r['light'] > 70:
                            guard_notes.append('Avoid foliar sprays right now (intense sun/heat causes leaf burn); spray after 4 PM.')
                    if state['rain_prob'] is not None and state['rain_prob'] >= 60:
                        guard_notes.append(f"High regional rain probability ({state['rain_prob']}%): postpone foliar sprays to prevent wash-off.")

                    if guard_notes:
                        guardrail_lbl.set_text('Sensor Guardrail: ' + ' | '.join(guard_notes))
                    else:
                        guardrail_lbl.set_text('Sensor Guardrail: Microclimate conditions are currently clear for scheduled inputs.')

                    # Rebuild Interactive Fertilizer Checklist
                    checklist_box.clear()
                    with checklist_box:
                        for task_id, target_day, title, desc in meta['schedule']:
                            due_dt = (sow_dt + timedelta(days=target_day)).isoformat()
                            done = load_task_done(crop, task_id)
                            due_tag = 'DONE' if done else ('DUE NOW' if das >= target_day else f'Day {target_day}')
                            tag_col = 'positive' if done else ('warning' if das >= target_day else 'grey-7')

                            with ui.row().classes('w-full items-start justify-between bg-slate-950/70 p-3 rounded-lg border border-slate-800 no-wrap'):
                                # Factory closure binds current loop `crop` and `task_id` by value (avoids late-binding bug)
                                def make_cb_handler(c: str = crop, tid: str = task_id):
                                    def _on_chg(ev: Any) -> None:
                                        save_task_done(c, tid, bool(ev.value))
                                        refresh_planner_ui()
                                    return _on_chg

                                cb = ui.checkbox(value=done, on_change=make_cb_handler())
                                with ui.column().classes('flex-1 gap-0'):
                                    ui.label(f'{title} ({due_dt})').classes('text-sm font-semibold text-slate-100')
                                    ui.label(desc).classes('text-xs text-slate-400')
                                ui.badge(due_tag, color=tag_col)

                    # Rebuild Multi-Crop Suitability Cards from Recent SQLite Averages (last 30 LoRa packets)
                    df_avg = fetch_recent_df(limit=30)
                    if not df_avg.empty:
                        avg_t = float(df_avg['temp'].mean())
                        avg_h = float(df_avg['hum'].mean())
                        avg_s = float(df_avg['soil'].mean())
                        avg_l = float(df_avg['light'].mean())
                        suitability_basis_lbl.set_text(
                            f'Based on last {len(df_avg)} Field Node packets: Avg Temp {avg_t:.1f}°C | '
                            f'Avg RH {avg_h:.0f}% | Avg Soil {avg_s:.0f}% | Avg Light {avg_l:.0f}%'
                        )
                    else:
                        avg_t, avg_h, avg_s, avg_l = 27.0, 58.0, 52.0, 70.0
                        suitability_basis_lbl.set_text('No telemetry logged yet — displaying baseline preview (27°C, 58% RH, 52% Soil).')

                    suitability_box.clear()
                    with suitability_box:
                        for cname in state['crop_profiles'].keys():
                            sc, rating, hint = score_crop_suitability(cname, avg_t, avg_h, avg_s, avg_l)
                            col = 'positive' if sc >= 80 else ('warning' if sc >= 60 else 'negative')
                            with ui.card().classes('w-full bg-slate-950/80 border border-slate-800 rounded-lg p-3'):
                                with ui.row().classes('w-full items-center justify-between'):
                                    ui.label(cname).classes('text-sm font-bold text-slate-100')
                                    ui.badge(f'{rating} — {sc}%', color=col)
                                ui.linear_progress(value=sc / 100.0, show_value=False).props(f'rounded size=8px color={col}').classes('my-1')
                                ui.label(hint).classes('text-xs text-slate-400')

            # ================================================================
            # TAB 4: DEDICATED GEMINI API HUB (KEY VAULT, MODEL, TEST, Q&A)
            # ================================================================
            with ui.tab_panel(tab_gemini).classes('p-0 flex flex-col gap-4'):
                with ui.grid(columns=2).classes('w-full gap-4'):
                    # Left Card: API Configuration, Model Selection & Demo Mode Switch
                    with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-5 flex flex-col gap-3'):
                        with ui.row().classes('w-full items-center justify-between'):
                            ui.label('Gemini API Configuration').classes('text-base font-bold text-emerald-400')
                            api_status_badge = ui.badge(
                                'KEY SAVED' if state['gemini_key'] else 'OFFLINE FALLBACK ONLY',
                                color='positive' if state['gemini_key'] else 'warning',
                            )

                        ui.label('Powers Hybrid Gemini Vision leaf screening and live telemetry-aware agronomist Q&A. Stored locally in SQLite; leave blank or toggle Force Offline to demonstrate offline CV fallback.').classes('text-xs text-slate-400')

                        gem_key_in = ui.input(
                            label='Google AI Studio Gemini API Key',
                            value=state['gemini_key'],
                            password=True,
                            password_toggle_button=True,
                            placeholder='AIza...',
                        ).props('outlined dense dark').classes('w-full')

                        gem_model_sel = ui.select(
                            options=GEMINI_MODELS,
                            value=state['gemini_model'] if state['gemini_model'] in GEMINI_MODELS else GEMINI_MODELS[0],
                            label='Multimodal Vision Model',
                        ).props('outlined dense dark').classes('w-full')

                        force_offline_sw = ui.switch(
                            'Force Offline Fallback Mode (Demo Switch)',
                            value=state['force_offline'],
                        ).on_value_change(lambda e: state.__setitem__('force_offline', bool(e.value)))

                        with ui.row().classes('w-full gap-2'):
                            def save_gemini_cfg() -> None:
                                """Saves Gemini API key and model selection to local SQLite `app_settings`."""
                                state['gemini_key'] = (gem_key_in.value or '').strip()
                                state['gemini_model'] = str(gem_model_sel.value or GEMINI_MODELS[0])
                                save_setting('gemini_key', state['gemini_key'])
                                save_setting('gemini_model', state['gemini_model'])
                                if state['gemini_key']:
                                    api_status_badge.set_text('KEY SAVED')
                                    api_status_badge.props('color=positive')
                                    ui.notify(f"Saved Gemini config ({state['gemini_model']}).", type='positive')
                                else:
                                    api_status_badge.set_text('OFFLINE FALLBACK ONLY')
                                    api_status_badge.props('color=warning')
                                    ui.notify('API key cleared; running in offline fallback mode.', type='info')

                            async def test_gemini_api() -> None:
                                """Sends a minimal ping prompt to verify API key validity and measure RTT latency."""
                                key = (gem_key_in.value or '').strip()
                                model = str(gem_model_sel.value or GEMINI_MODELS[0])
                                if not key:
                                    ui.notify('Enter a Gemini API key first.', type='warning')
                                    return
                                t0 = time.time()
                                url = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
                                payload = {'contents': [{'parts': [{'text': 'Reply with exactly: NutriNova Gemini OK'}]}]}
                                try:
                                    r = await http_client.post(
                                        url,
                                        json=payload,
                                        headers={'x-goog-api-key': key, 'Content-Type': 'application/json'},
                                        timeout=12.0,
                                    )
                                    r.raise_for_status()
                                    ms = int((time.time() - t0) * 1000)
                                    api_status_badge.set_text(f'ONLINE ({ms} ms)')
                                    api_status_badge.props('color=positive')
                                    ui.notify(f'Gemini API reachable ({model}, {ms} ms)!', type='positive')
                                except Exception as ex:
                                    api_status_badge.set_text('UNREACHABLE')
                                    api_status_badge.props('color=negative')
                                    ui.notify(f'Gemini API test failed: {ex}', type='negative')

                            ui.button('Save Config', icon='save', on_click=save_gemini_cfg, color='primary').classes('flex-1')
                            ui.button('Test Connection', icon='bolt', on_click=test_gemini_api, color='secondary').props('outline').classes('flex-1')

                    # Right Card: Live Telemetry-Aware Agronomist Q&A Console
                    with ui.card().classes('w-full bg-slate-900/90 border border-slate-700/80 rounded-xl p-5 flex flex-col gap-3'):
                        ui.label('Telemetry-Aware Gemini Agronomist Assistant').classes('text-base font-bold text-emerald-400')
                        ui.label('Ask any question about irrigation, spoilage, or crop stress—your latest Field Node telemetry is injected automatically.').classes('text-xs text-slate-400')

                        qa_input = ui.textarea(
                            label='Ask NutriNova AI',
                            placeholder='e.g. Based on my current soil moisture and VPD, how much should I irrigate today?',
                        ).props('outlined dark rows=3').classes('w-full')

                        async def ask_gemini_agronomist() -> None:
                            """Injects live ESP32 sensor readings into user questions sent to Gemini (with offline fallback)."""
                            q = (qa_input.value or '').strip()
                            if not q:
                                ui.notify('Type a question first.', type='warning')
                                return
                            r = state['latest_reading']
                            ctx = (
                                f"Crop={state['selected_crop']}, Temp={r['temp']:.1f}C, RH={r['hum']:.0f}%, "
                                f"VPD={r['vpd']:.2f}kPa, Soil={r['soil']}%, Light={r['light']}%, Gas={r['gas']} ADC"
                                if r else f"Crop={state['selected_crop']} (no live packet yet)"
                            )
                            if not state['gemini_key'] or state['force_offline']:
                                qa_md.set_content(
                                    f'**Offline Agronomic Summary ({ctx}):**\n'
                                    '- Gemini API is offline or disabled. Check the **Live Telemetry** advisory banner and **Input & Crop Planner** guardrails for local offline recommendations.'
                                )
                                return

                            qa_btn.disable()
                            qa_md.set_content('_Querying Gemini..._')
                            url = f"https://generativelanguage.googleapis.com/v1beta/models/{state['gemini_model']}:generateContent"
                            prompt = (
                                f'You are NutriNova, an agronomic IoT advisor. Live sensor snapshot: {ctx}.\n'
                                f'User question: {q}\nGive a concise, practical answer in under 150 words.'
                            )
                            try:
                                resp = await http_client.post(
                                    url,
                                    json={'contents': [{'parts': [{'text': prompt}]}]},
                                    headers={'x-goog-api-key': state['gemini_key'], 'Content-Type': 'application/json'},
                                    timeout=20.0,
                                )
                                resp.raise_for_status()
                                parts = resp.json()['candidates'][0]['content']['parts']
                                qa_md.set_content('\n'.join(p.get('text', '') for p in parts if 'text' in p))
                            except Exception as ex:
                                qa_md.set_content(f'**Offline Fallback:** Could not reach Gemini API (`{ex}`). Rely on local agronomic guardrails.')
                            finally:
                                qa_btn.enable()

                        qa_btn = ui.button('Ask with Live Telemetry', icon='send', color='primary', on_click=ask_gemini_agronomist).classes('w-full')
                        qa_md = ui.markdown('_Responses will appear here._').classes('text-sm text-slate-200 bg-slate-950/70 p-4 rounded-lg border border-slate-800')

    # ========================================================================
    # 7. IN-PLACE WEBSOCKET DOM RENDERER & GATEWAY POLLING LOOP
    # ========================================================================
    def set_conn_banner(text: str, icon: str, color: str, chip_text: str, chip_color: str) -> None:
        """Updates the top status chip and Tab 1 connectivity bar without rebuilding surrounding layout."""
        conn_lbl.set_text(text)
        conn_icon.props(f'name={icon} color={color}')
        live_chip.set_text(chip_text)
        live_chip.props(f'color={chip_color}')

    def render_telemetry(
        soil: int, temp: float, hum: float, light: int, vpd: float, gas: int, rssi: int, ai_prob: int,
        status: str, risk: str, advice: str
    ) -> None:
        """
        Pushes granular DOM diffs over WebSockets to update KPIs, badges, advisory banner,
        Plotly gauges, trendline, SQLite table, disease risk bars, and planner guardrails.
        """
        prof = current_profile()

        # Patch all 8 KPI value labels & threshold color badges in place
        lbl_soil.set_text(f'{soil} %')
        bdg_soil.set_text('Dry Deficit' if soil < prof['soil_dry'] else ('Waterlog' if soil > prof['soil_wet'] else 'Optimal'))
        bdg_soil.props(f"color={'negative' if (soil < prof['soil_dry'] or soil > prof['soil_wet']) else 'positive'}")

        lbl_temp.set_text(f'{temp:.1f} °C')
        bdg_temp.set_text('Heat Stress' if temp > prof['temp_limit'] else 'Nominal')
        bdg_temp.props(f"color={'negative' if temp > prof['temp_limit'] else 'positive'}")

        lbl_hum.set_text(f'{hum:.0f} %')
        bdg_hum.set_text('High RH' if hum > 82 else 'Balanced')
        bdg_hum.props(f"color={'warning' if hum > 82 else 'info'}")

        lbl_light.set_text(f'{light} %')
        bdg_light.set_text('Direct Sun' if light > 75 else ('Ambient' if light > 25 else 'Shade / Dark'))
        bdg_light.props(f"color={'warning' if light > 75 else 'grey-7'}")

        lbl_vpd.set_text(f'{vpd:.2f} kPa')
        bdg_vpd.set_text('Stress' if vpd > 1.6 else 'Optimal')
        bdg_vpd.props(f"color={'negative' if vpd > 1.6 else 'positive'}")

        lbl_gas.set_text(f'{gas} ADC')
        bdg_gas.set_text('VOC Alert' if gas > prof['gas'] else 'Clear')
        bdg_gas.props(f"color={'negative' if gas > prof['gas'] else 'positive'}")

        lbl_ai.set_text(f'{ai_prob} %')
        bdg_ai.set_text('High Risk' if ai_prob > 50 else 'Safe')
        bdg_ai.props(f"color={'negative' if ai_prob > 50 else 'positive'}")

        lbl_rssi.set_text(f'{rssi} dBm')
        bdg_rssi.set_text('Strong' if rssi > -90 else ('Fair' if rssi > -110 else 'Weak'))
        bdg_rssi.props(f"color={'positive' if rssi > -90 else ('warning' if rssi > -110 else 'negative')}")

        # Restyle the agronomic advisory banner to match severity tier
        if risk == 'Nominal':
            adv_card.classes(replace='w-full bg-emerald-950/60 border border-emerald-700/70 rounded-xl px-4 py-3')
            adv_icon.props('name=check_circle color=positive')
            adv_lbl.set_text(f'Status: {status} — {advice}')
        elif risk == 'Moderate':
            adv_card.classes(replace='w-full bg-amber-950/60 border border-amber-600/80 rounded-xl px-4 py-3')
            adv_icon.props('name=warning color=warning')
            adv_lbl.set_text(f'Warning: {status} — {advice}')
        else:
            adv_card.classes(replace='w-full bg-rose-950/70 border border-rose-600/90 rounded-xl px-4 py-3')
            adv_icon.props('name=error color=negative')
            adv_lbl.set_text(f'CRITICAL ALERT: {status} — {advice}')

        # Update Plotly gauges and multi-sensor historical trendline in place
        gauge_soil.update_figure(build_gauge(soil, 'Soil Moisture (%)', 100, prof['soil_dry'], prof['soil_wet'], '#38bdf8', reverse=True))
        gauge_temp.update_figure(build_gauge(temp, 'Temperature (°C)', 50, 30, prof['temp_limit'], '#fb923c'))
        gauge_gas.update_figure(build_gauge(gas, 'VOC Gases (ADC)', 4095, prof['gas'] - 300, prof['gas'], '#fb7185'))

        df_recent = fetch_recent_df(limit=100)
        trend_plot.update_figure(build_trend_figure(df_recent))
        log_table.rows = df_recent.to_dict('records')
        log_table.update()

        # Propagate live telemetry updates to Tab 2 (Disease Risk) and Tab 3 (Crop Planner)
        refresh_disease_risk_ui()
        refresh_planner_ui()

    def on_crop_change(e: Any) -> None:
        """Instantly re-evaluates thresholds, gauges, and planner schedules when active crop changes."""
        if e.value in state['crop_profiles']:
            state['selected_crop'] = e.value
            subtitle_lbl.set_text(f"Crop: {state['selected_crop']} | Gateway: {state['gateway_host']}")
            r = state['latest_reading']
            if r is not None:
                status, risk, advice = predict_plant_condition(
                    r['temp'], r['hum'], r['gas'], r['soil'], r['vpd'], r['light'], current_profile()
                )
                render_telemetry(
                    r['soil'], r['temp'], r['hum'], r['light'], r['vpd'], r['gas'], r['rssi'],
                    r['ai_prob'], status, risk, advice
                )
            else:
                refresh_planner_ui()

    crop_select.on_value_change(on_crop_change)

    async def poll_gateway() -> None:
        """
        1 Hz non-blocking polling loop against the Base Station HTTP API (`/api/data`):
          1. Syncs Base Station Wi-Fi mode (STA/AP) and closed-loop remote mute status.
          2. Detects Field Node standby (`broadcasting=false`) and stale links (>12s).
          3. Deduplicates packets via `packet_id`, runs VPD + Random Forest inference,
             commits to SQLite, triggers rate-limited Telegram alerts, and patches UI.
        """
        if not state['is_running']:
            return

        url = f"http://{state['gateway_host']}/api/data"
        try:
            resp = await http_client.get(url, timeout=2.0)
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            set_conn_banner(
                f"Cannot reach Base Station at {url}. Check Wi-Fi mode (SoftAP=192.168.4.1 or Router IP).",
                'wifi_off', 'negative', 'NO WI-FI LINK', 'negative'
            )
            return

        # Sync Base Station Wi-Fi mode badge & closed-loop remote mute status
        wmode = str(data.get('wifi_mode', '--'))
        state['wifi_mode'] = wmode
        wifi_mode_chip.set_text(f"MODE: {'SoftAP' if wmode == 'AP' else ('Router' if wmode == 'STA' else wmode)}")
        wifi_mode_chip.props(f"color={'purple-7' if wmode == 'AP' else 'teal-7'}")

        state['mute_pending'] = bool(data.get('mute_pending', False))
        if 'buzzer_muted' in data:
            state['buzzer_muted'] = str(data.get('buzzer_muted', False)).lower() == 'true'
        update_mute_buttons()

        # Base Station is reachable over Wi-Fi, waiting for first 433 MHz LoRa packet
        if not data.get('has_packet', False):
            set_conn_banner(
                f"Wi-Fi Connected ({wmode} @ {state['gateway_host']}). Waiting for first 433 MHz LoRa packet...",
                'sensors', 'info', 'WAITING LORA', 'info'
            )
            return

        rssi_val = int(data.get('rssi', -120))
        age_sec = round(int(data.get('age_ms', 0)) / 1000.0, 1)
        pkt_id = int(data.get('packet_id', 0))

        # Field Node is powered on in Standby mode (waiting for physical SW1 press)
        if str(data.get('broadcasting', True)).lower() == 'false':
            set_conn_banner(
                f"Gateway Online | LoRa RSSI: {rssi_val} dBm | Press Physical Button 1 on Field Node to start telemetry.",
                'pause_circle', 'warning', 'FIELD STANDBY', 'warning'
            )
            return

        # Stale-link watchdog: warn operator if no fresh LoRa packet arrived in 12 seconds
        if age_sec > 12.0:
            set_conn_banner(
                f"Wi-Fi OK, but last LoRa packet was {age_sec}s ago (RSSI {rssi_val} dBm). Check Field Node power/range.",
                'signal_wifi_statusbar_connected_no_internet_4', 'warning', f'STALE ({age_sec}s)', 'warning'
            )
            return

        set_conn_banner(
            f"Live Link | {wmode}: {state['gateway_host']} | LoRa RSSI: {rssi_val} dBm | Packet #{pkt_id}",
            'wifi', 'positive', 'LIVE', 'positive'
        )

        # Monotonic packet_id deduplication prevents logging identical packets between 2.5s LoRa intervals
        if pkt_id == state['last_packet_id']:
            return
        state['last_packet_id'] = pkt_id

        # Parse verified sensor payload from JSON
        temp_val = float(data.get('temperature', 0.0))
        hum_val = float(data.get('humidity', 0.0))
        gas_val = int(data.get('gas_adc', 0))
        soil_val = int(data.get('soil_moisture', 0))
        light_val = int(data.get('light_percent', 0))

        # Run Tetens VPD physics, deterministic crop heuristics, and Random Forest stress probability
        vpd_val = calculate_vpd(temp_val, hum_val)
        status, risk, advice = predict_plant_condition(
            temp_val, hum_val, gas_val, soil_val, vpd_val, light_val, current_profile()
        )
        ai_prob = (
            int(ai_model.predict_proba([[temp_val, hum_val, gas_val, soil_val, vpd_val]])[0][1] * 100)
            if ai_model is not None else 0
        )

        # Commit packet to local SQLite database for offline audit trail & trend charts
        timestamp = datetime.now().strftime('%H:%M:%S')
        if db_conn is not None:
            db_conn.execute(
                'INSERT INTO telemetry VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (timestamp, temp_val, hum_val, gas_val, soil_val, light_val, vpd_val, rssi_val, status, risk),
            )
            db_conn.commit()

        state['latest_reading'] = {
            'soil': soil_val, 'temp': temp_val, 'hum': hum_val, 'light': light_val,
            'vpd': vpd_val, 'gas': gas_val, 'rssi': rssi_val, 'ai_prob': ai_prob,
        }

        # Anti-spam Telegram push alert (enforces 5-minute / 300-second cooldown between alerts)
        if risk == 'Critical' or ai_prob > 85:
            if time.time() - state['last_alert_time'] > 300:
                msg = (
                    f"*Crop:* {state['selected_crop']}\n*Status:* {status}\n"
                    f"*AI Risk:* {ai_prob}%\n*LoRa RSSI:* {rssi_val} dBm\n*Action:* {advice}"
                )
                await send_telegram_alert(http_client, state['tg_token'], state['tg_chat_id'], msg)
                state['last_alert_time'] = time.time()

        render_telemetry(
            soil_val, temp_val, hum_val, light_val, vpd_val, gas_val, rssi_val,
            ai_prob, status, risk, advice
        )

    # Periodic NiceGUI timer (inactive until user clicks "Start Link")
    poll_timer = ui.timer(state['poll_interval'], poll_gateway, active=False)

    def start_link() -> None:
        """Activates the 1 Hz asynchronous gateway polling timer."""
        state['is_running'] = True
        poll_timer.activate()
        set_conn_banner(f"Connecting to http://{state['gateway_host']}/api/data ...", 'sync', 'info', 'CONNECTING', 'info')

    def stop_link() -> None:
        """Pauses gateway polling without clearing displayed charts or SQLite history."""
        state['is_running'] = False
        poll_timer.deactivate()
        set_conn_banner('Telemetry Link Paused.', 'pause', 'warning', 'PAUSED', 'warning')

    start_btn.on_click(start_link)
    stop_btn.on_click(stop_link)

    # Initial UI population from SQLite snapshot (ensures charts & KPIs show prior data immediately on launch)
    df_init = fetch_recent_df(limit=100)
    if not df_init.empty:
        last = df_init.iloc[0]
        prob = (
            int(ai_model.predict_proba([[last['temp'], last['hum'], last['gas'], last['soil'], last['vpd']]])[0][1] * 100)
            if ai_model is not None else 0
        )
        state['latest_reading'] = {
            'soil': int(last['soil']), 'temp': float(last['temp']), 'hum': float(last['hum']),
            'light': int(last['light']), 'vpd': float(last['vpd']), 'gas': int(last['gas']),
            'rssi': int(last['rssi']), 'ai_prob': prob,
        }
        render_telemetry(
            int(last['soil']), float(last['temp']), float(last['hum']), int(last['light']),
            float(last['vpd']), int(last['gas']), int(last['rssi']), prob,
            str(last['status']), str(last['risk']), 'Loaded last recorded SQLite snapshot. Click Start Link for live telemetry.'
        )
    else:
        refresh_disease_risk_ui()
        refresh_planner_ui()

    async def on_disconnect() -> None:
        """Cleans up polling timers and async HTTP sockets when the desktop window closes."""
        poll_timer.deactivate()
        await http_client.aclose()

    client.on_disconnect(on_disconnect)


# ============================================================================
# 8. STANDALONE WINDOWS DESKTOP ENTRY POINT
# ============================================================================
if __name__ == '__main__':
    freeze_support()                   # Mandatory on Windows for pywebview / multiprocessing stability
    ui.run(
        native=True,                   # Launches standalone Edge WebView2 desktop window (no external browser)
        reload=False,                  # Must remain False on Windows native mode to avoid child-process crashes
        window_size=(1400, 880),
        title='NutriNova Edge-AI Hub v4.0',
        dark=True,
    )