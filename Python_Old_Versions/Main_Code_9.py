import streamlit as st
import requests
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import math
import time
from datetime import datetime
import sqlite3
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from typing import Tuple

# ==========================================
# 1. PAGE CONFIGURATION & CUSTOM UI THEME
# ==========================================
# Set up the browser tab title, favicon, and wide layout
st.set_page_config(page_title="Food and Nutrition | NutriNova Edge-AI", page_icon="🌱", layout="wide")

# Inject Custom Agronomic Dark Theme CSS to override Streamlit's default styling.
# This gives the metric cards a sleek, dark, professional aesthetic.
st.markdown("""
    <style>
    .stApp { background-color: #0E1117; color: #E0E0E0; }
    div[data-testid="metric-container"] {
        background-color: #1A1F24; border: 1px solid #2D3748;
        padding: 15px; border-radius: 10px; box-shadow: 0 4px 6px rgba(0,0,0,0.3);
    }
    .stSelectbox label, .stSlider label { color: #A0AEC0 !important; }
    </style>
""", unsafe_allow_html=True)


# ==========================================
# 2. SQLITE DATABASE SETUP
# ==========================================
def init_db():
    """
    Initializes a local SQLite database to permanently store telemetry.
    check_same_thread=False is required because Streamlit runs across multiple threads.
    """
    conn = sqlite3.connect('nutrinova.db', check_same_thread=False)
    c = conn.cursor()
    # Create the telemetry table if it doesn't exist yet
    c.execute('''CREATE TABLE IF NOT EXISTS telemetry
                 (timestamp TEXT, temp REAL, hum REAL, gas INTEGER, soil INTEGER, vpd REAL, status TEXT, risk TEXT)''')
    conn.commit()
    return conn


conn = init_db()


# ==========================================
# 3. MACHINE LEARNING: PREDICTIVE AI MODEL
# ==========================================
@st.cache_resource
def load_ai_model():
    """
    Trains a Random Forest AI classifier.
    @st.cache_resource ensures the model is only trained once when the app starts.
    In a production environment, you would load a pre-trained model file (.pkl) here.
    """
    np.random.seed(42)  # Ensure consistent synthetic data for demonstration

    # Generate synthetic historical data representing different crop states
    # Features are: [Temperature, Humidity, Gas_ADC, Soil_Moisture, VPD]
    healthy = np.random.normal(loc=[25, 60, 500, 60, 1.0], scale=[3, 10, 100, 10, 0.2], size=(500, 5))
    stress_drought = np.random.normal(loc=[32, 40, 600, 15, 2.2], scale=[2, 10, 100, 5, 0.2], size=(200, 5))
    stress_rot = np.random.normal(loc=[28, 85, 2000, 95, 0.5], scale=[2, 5, 300, 3, 0.1], size=(200, 5))

    # Combine the features (X) and create corresponding labels (y)
    X = np.vstack((healthy, stress_drought, stress_rot))
    y = np.hstack((np.zeros(500), np.ones(400)))  # 0 = Healthy, 1 = High Stress/Failure Probability

    # Train the Random Forest model
    model = RandomForestClassifier(n_estimators=50, max_depth=5, random_state=42)
    model.fit(X, y)
    return model


ai_model = load_ai_model()


# ==========================================
# 4. TELEGRAM ALERT SYSTEM
# ==========================================
def send_telegram_alert(bot_token, chat_id, message):
    """
    Sends an instant push notification to a Telegram phone app using the Telegram Bot API.
    Fails silently (pass) if there is no internet connection to avoid crashing the local dashboard.
    """
    if not bot_token or not chat_id: return
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {"chat_id": chat_id, "text": "🚨 *NutriNova Alert* 🚨\n\n" + message, "parse_mode": "Markdown"}
    try:
        requests.post(url, json=payload, timeout=2)
    except:
        pass


# ==========================================
# 5. SIDEBAR: DYNAMIC CROP PROFILES & COMMS
# ==========================================
# Initialize session state variables for the loop toggle and the anti-spam timer
if "is_running" not in st.session_state: st.session_state.is_running = False
if "last_alert_time" not in st.session_state: st.session_state.last_alert_time = 0

# Store crop profiles in session_state so user additions/deletions persist while the app is open
if "crop_profiles" not in st.session_state:
    st.session_state.crop_profiles = {
        "Groundnuts": {"temp_limit": 35.0, "soil_dry": 25, "soil_wet": 85, "gas": 1500},
        "Tomatoes": {"temp_limit": 32.0, "soil_dry": 40, "soil_wet": 80, "gas": 1200},
        "Millets": {"temp_limit": 38.0, "soil_dry": 15, "soil_wet": 90, "gas": 1800}
    }

st.sidebar.image("https://cdn-icons-png.flaticon.com/512/1892/1892747.png", width=60)
st.sidebar.title("⚙️ NutriNova Hub")
esp32_ip = st.sidebar.text_input("ESP32 IP Address", value="10.246.86.10")

st.sidebar.subheader("🌱 Dynamic Crop Profile")
# Changing this dropdown automatically updates all the logic and gauge thresholds below
selected_crop = st.sidebar.selectbox("Active Crop Type", list(st.session_state.crop_profiles.keys()))
profile = st.session_state.crop_profiles[selected_crop]

# --- ADD OR REMOVE CROPS UI ---
with st.sidebar.expander("🛠️ Manage Crop Profiles"):
    st.markdown("**➕ Add New Crop**")
    new_crop_name = st.text_input("Crop Name (e.g., Spinach)")
    new_temp = st.number_input("Max Temp (°C)", value=30.0, step=1.0)
    new_dry = st.number_input("Soil Dry Alert (%)", value=30, step=1)
    new_wet = st.number_input("Soil Waterlog Alert (%)", value=80, step=1)
    new_gas = st.number_input("VOC Spoilage Alert (ADC)", value=1200, step=50)

    # Save the new crop to the dictionary and rerun to update the dropdown
    if st.button("Save New Crop", use_container_width=True):
        if new_crop_name and new_crop_name not in st.session_state.crop_profiles:
            st.session_state.crop_profiles[new_crop_name] = {
                "temp_limit": new_temp, "soil_dry": new_dry, "soil_wet": new_wet, "gas": new_gas
            }
            st.rerun()
        elif new_crop_name in st.session_state.crop_profiles:
            st.error("Crop already exists!")

    st.markdown("---")
    st.markdown("**❌ Delete Crop**")
    crop_to_remove = st.selectbox("Select Crop to Remove", list(st.session_state.crop_profiles.keys()))

    # Delete the selected crop, ensuring at least one profile always remains
    if st.button("Delete Selected Crop", use_container_width=True):
        if len(st.session_state.crop_profiles) > 1:
            del st.session_state.crop_profiles[crop_to_remove]
            st.rerun()
        else:
            st.error("Cannot delete the last remaining crop profile.")

st.sidebar.subheader("📱 Telegram Notifications")
tg_token = st.sidebar.text_input("Bot Token (Optional)", type="password")
tg_chat_id = st.sidebar.text_input("Chat ID (Optional)")

# Connection Control Buttons
col_start, col_stop = st.sidebar.columns(2)
if col_start.button("▶️ Start Link", use_container_width=True): st.session_state.is_running = True
if col_stop.button("⏹️ Stop Link", use_container_width=True): st.session_state.is_running = False

st.sidebar.markdown("---")
# Hardware control and Database management
if st.sidebar.button("🔕 Remote Mute Buzzer", use_container_width=True):
    try:
        requests.get(f"http://{esp32_ip}/api/mute", timeout=2)
    except:
        pass
if st.sidebar.button("🗑️ Clear Database", use_container_width=True):
    conn.execute("DELETE FROM telemetry")
    conn.commit()


# ==========================================
# 6. LOGIC & CHART FUNCTIONS
# ==========================================
def calculate_vpd(temp: float, hum: float) -> float:
    """Calculates Vapor Pressure Deficit (VPD) using the Tetens equation."""
    if temp == 0 and hum == 0: return 0.0
    vp_sat = 0.61078 * math.exp((17.27 * temp) / (temp + 237.3))
    return round(vp_sat - (vp_sat * (hum / 100.0)), 2)


def predict_plant_condition(temp: float, hum: float, gas: int, soil: int, vpd: float) -> Tuple[str, str, str]:
    """
    Agronomic heuristic engine evaluating telemetry against the ACTIVE Crop Profile thresholds.
    """
    if soil < profile["soil_dry"]:
        return ("Severe Moisture Deficit", "High", "Root zone depleted. Trigger drip irrigation immediately.")
    elif soil > profile["soil_wet"] and gas > profile["gas"]:
        return ("Waterlogging & Root Rot Risk", "Critical", "Anaerobic root decomposition detected. Cease irrigation.")
    elif vpd > 2.0 or temp > profile["temp_limit"]:
        return (
        "Canopy Thermal / VPD Stress", "High", "High VPD forcing stomatal closure. Deploy shade nets or misting.")
    elif hum > 82.0 and gas > profile["gas"]:
        return (
        "Fungal Foliar Hazard", "Moderate", "High humidity and VOCs promote fungal spread. Improve canopy airflow.")
    else:
        return (
        "Optimal Growth Conditions", "Nominal", "Microclimate balanced. Maintain standard fertigation schedule.")


def get_gauge(val, title, r_max, t_warn, t_crit, color, reverse=False):
    """
    Dynamic gauge generator.
    reverse=True is used for Soil Moisture, where low values are critical (red) and high values are safe (green).
    """
    steps = [
        {'range': [0, t_warn], 'color': "#bbf7d0" if not reverse else "#fecaca"},
        {'range': [t_warn, t_crit], 'color': "#fef08a"},
        {'range': [t_crit, r_max], 'color': "#fecaca" if not reverse else "#bbf7d0"}
    ]
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=val, title={'text': title, 'font': {'size': 16, 'color': 'white'}},
        gauge={'axis': {'range': [0, r_max]}, 'bar': {'color': color}, 'steps': steps,
               'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75,
                             'value': t_warn if reverse else t_crit}}
    ))
    fig.update_layout(height=240, margin=dict(l=10, r=10, t=40, b=10), paper_bgcolor='rgba(0,0,0,0)',
                      font={'color': 'white'})
    return fig


# ==========================================
# 7. UI PLACEHOLDERS (Zero-Flicker Architecture)
# ==========================================
# We define empty container slots (st.empty) up front, so we can inject new data into them later
# inside the while loop, completely bypassing the need for Streamlit to reload the entire page.
st.title("🌱 Food and Nutrition | NutriNova: Edge-AI Autonomous Monitor")
st.caption(f"Currently optimized for: **{selected_crop}** (Scaling thresholds automatically applied)")
connection_status = st.empty()

# 6 KPI Metric slots
m1, m2, m3, m4, m5, m6 = st.columns(6)
met_soil, met_temp, met_hum = m1.empty(), m2.empty(), m3.empty()
met_vpd, met_gas, met_ai = m4.empty(), m5.empty(), m6.empty()

st.markdown("---")
advisory_banner = st.empty()

# 3 Gauge slots
cg1, cg2, cg3 = st.columns(3)
with cg1: gauge_soil_slot = st.empty()
with cg2: gauge_temp_slot = st.empty()
with cg3: gauge_gas_slot = st.empty()

st.markdown("---")
chart_trend_slot = st.empty()
with st.expander("📊 View SQL Database Log", expanded=False): table_slot = st.empty()


def render_ui(soil, temp, hum, vpd, gas, ai_prob, status, risk, advice):
    """Pushes all the processed data, text, and charts into the pre-allocated st.empty() slots."""

    # Update Top Metrics
    met_soil.metric("Soil Moisture", f"{soil} %", delta="Volumetric")
    met_temp.metric("Canopy Temp", f"{temp:.1f} °C")
    met_hum.metric("Humidity", f"{hum:.0f} %")
    met_vpd.metric("VPD Index", f"{vpd} kPa", delta="Stress" if vpd > 1.6 else "Opt", delta_color="inverse")
    met_gas.metric("Gas (VOC)", f"{gas} ADC", delta="Alert" if gas > profile["gas"] else "Clear", delta_color="inverse")

    # Update Machine Learning Prediction Metric
    met_ai.metric("AI Stress Prediction", f"{ai_prob}%", delta="High Risk" if ai_prob > 50 else "Safe",
                  delta_color="inverse" if ai_prob > 50 else "normal")

    # Update Alert Banners
    if risk == "Nominal":
        advisory_banner.success(f"**Status: {status}** | {advice}")
    elif risk == "Moderate":
        advisory_banner.warning(f"**Warning: {status}** | {advice}")
    else:
        advisory_banner.error(f"**CRITICAL ALERT: {status}** | {advice}")

    # Update Plotly Gauges (using unique keys with time.time() to force Plotly to redraw inside the slot)
    gauge_soil_slot.plotly_chart(
        get_gauge(soil, "Soil Moisture (%)", 100, profile["soil_dry"], profile["soil_wet"], "#0284c7", reverse=True),
        use_container_width=True, key=f"s_{time.time()}")
    gauge_temp_slot.plotly_chart(get_gauge(temp, "Temperature (°C)", 50, 30, profile["temp_limit"], "#f97316"),
                                 use_container_width=True, key=f"t_{time.time()}")
    gauge_gas_slot.plotly_chart(
        get_gauge(gas, "VOC Gases (ADC)", 4095, profile["gas"] - 300, profile["gas"], "#f43f5e"),
        use_container_width=True, key=f"g_{time.time()}")

    # Query the last 100 entries from SQLite for the trend chart
    df = pd.read_sql_query("SELECT * FROM telemetry ORDER BY timestamp DESC LIMIT 100", conn)
    if not df.empty:
        df = df.iloc[::-1]  # Reverse the dataframe so the oldest data is on the left of the chart
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        fig.add_trace(go.Scatter(x=df["timestamp"], y=df["soil"], name="Soil (%)", line=dict(color="#0284c7")),
                      secondary_y=False)
        fig.add_trace(go.Scatter(x=df["timestamp"], y=df["temp"], name="Temp (°C)", line=dict(color="#f97316")),
                      secondary_y=False)
        fig.add_trace(
            go.Scatter(x=df["timestamp"], y=df["gas"], name="Gas (ADC)", line=dict(color="#f43f5e", dash="dot")),
            secondary_y=True)

        fig.update_layout(height=300, margin=dict(l=10, r=10, t=30, b=10), template="plotly_dark",
                          title="SQL Database Telemetry Trends")
        chart_trend_slot.plotly_chart(fig, use_container_width=True, key=f"ch_{time.time()}")
        table_slot.dataframe(df.iloc[::-1], use_container_width=True, hide_index=True)


# ==========================================
# 8. MAIN TELEMETRY LOOP
# ==========================================
if st.session_state.is_running:
    while st.session_state.is_running:
        try:
            # 1. Poll the ESP32 for the JSON Payload
            response = requests.get(f"http://{esp32_ip}/api/data", timeout=2)
            data = response.json()

            # 2. Check if the Physical Hardware is waiting for the Start button
            if str(data.get("broadcasting", True)).lower() == "false":
                connection_status.warning(f"⏳ Connected. Press Physical Button 1 on the ESP32 to start telemetry.")
                time.sleep(2)
                continue  # Skip the rest of the loop and wait

            temp_val = float(data.get("temperature", 0.0))
            hum_val = float(data.get("humidity", 0.0))
            gas_val = int(data.get("gas_adc", 0))
            soil_val = int(data.get("soil_moisture", 0))
            connection_status.success(f"✅ Receiving Live Data (AI Engine Active)")

        except Exception:
            # Fallback data if Wi-Fi disconnects momentarily
            connection_status.error(f"❌ Connection to {esp32_ip} failed. Retrying...")
            temp_val, hum_val, gas_val, soil_val = 27.5, 54.0, 680, 45

            # 3. Process the heuristics
        vpd_val = calculate_vpd(temp_val, hum_val)
        status, risk, advice = predict_plant_condition(temp_val, hum_val, gas_val, soil_val, vpd_val)

        # 4. ML Prediction: Returns the percentage probability (0-100%) that the crop is entering a stress state
        ai_prob = int(ai_model.predict_proba([[temp_val, hum_val, gas_val, soil_val, vpd_val]])[0][1] * 100)

        # 5. Insert the new row into the SQLite Database
        timestamp = datetime.now().strftime("%H:%M:%S")
        conn.execute("INSERT INTO telemetry VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (timestamp, temp_val, hum_val, gas_val, soil_val, vpd_val, status, risk))
        conn.commit()

        # 6. Telegram Alert Anti-Spam (Limits SMS to max 1 message every 300 seconds / 5 minutes)
        if risk == "Critical" or ai_prob > 85:
            if time.time() - st.session_state.last_alert_time > 300:
                msg = f"*Crop:* {selected_crop}\n*Status:* {status}\n*AI Prediction:* {ai_prob}% Failure Risk\n*Action:* {advice}"
                send_telegram_alert(tg_token, tg_chat_id, msg)
                st.session_state.last_alert_time = time.time()  # Reset the spam timer

        # 7. Push all updates to the UI
        render_ui(soil_val, temp_val, hum_val, vpd_val, gas_val, ai_prob, status, risk, advice)
        time.sleep(2)  # Enforced loop throttle to prevent overwhelming the SQLite database

# If the loop is paused, but we have database history, render the last known state statically
elif len(pd.read_sql_query("SELECT * FROM telemetry LIMIT 1", conn)) > 0:
    connection_status.warning("⏸️ Telemetry Paused. Displaying last known DB data.")
    last_row = pd.read_sql_query("SELECT * FROM telemetry ORDER BY timestamp DESC LIMIT 1", conn).iloc[0]
    prob = int(ai_model.predict_proba(
        [[last_row['temp'], last_row['hum'], last_row['gas'], last_row['soil'], last_row['vpd']]])[0][1] * 100)
    render_ui(last_row['soil'], last_row['temp'], last_row['hum'], last_row['vpd'], last_row['gas'], prob,
              last_row['status'], last_row['risk'], "System Offline.")

# First time launch, DB is empty, loop is stopped
else:
    connection_status.info("Click 'Start Link' in the sidebar to begin receiving telemetry.")