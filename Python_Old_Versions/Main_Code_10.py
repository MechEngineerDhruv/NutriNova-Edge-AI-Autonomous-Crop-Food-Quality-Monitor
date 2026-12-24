import streamlit as st
import requests
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import math
import time
import json
import serial
from datetime import datetime
import sqlite3
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from typing import Tuple

# ==========================================
# 1. PAGE CONFIGURATION & CUSTOM UI THEME
# ==========================================
st.set_page_config(page_title="NutriNova Edge-AI (LoRa)", page_icon="🌱", layout="wide")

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
    """Initializes a local SQLite database for LoRa + 4-pin LM393 LDR telemetry."""
    conn = sqlite3.connect('nutrinova_lora.db', check_same_thread=False)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS telemetry
                 (timestamp TEXT, temp REAL, hum REAL, gas INTEGER, soil INTEGER,
                  light INTEGER, vpd REAL, rssi INTEGER, status TEXT, risk TEXT)''')
    conn.commit()
    return conn


conn = init_db()


# ==========================================
# 3. MACHINE LEARNING: PREDICTIVE AI MODEL
# ==========================================
@st.cache_resource
def load_ai_model():
    """
    Trains a Random Forest classifier once on startup to predict crop stress probability.
    Features: [Temperature, Humidity, Gas_ADC, Soil_Moisture, VPD]
    """
    np.random.seed(42)
    healthy = np.random.normal(loc=[25, 60, 500, 60, 1.0], scale=[3, 10, 100, 10, 0.2], size=(500, 5))
    stress_drought = np.random.normal(loc=[32, 40, 600, 15, 2.2], scale=[2, 10, 100, 5, 0.2], size=(200, 5))
    stress_rot = np.random.normal(loc=[28, 85, 2000, 95, 0.5], scale=[2, 5, 300, 3, 0.1], size=(200, 5))

    X = np.vstack((healthy, stress_drought, stress_rot))
    y = np.hstack((np.zeros(500), np.ones(400)))  # 0 = Healthy, 1 = High Stress/Spoilage Risk

    model = RandomForestClassifier(n_estimators=50, max_depth=5, random_state=42)
    model.fit(X, y)
    return model


ai_model = load_ai_model()


# ==========================================
# 4. TELEGRAM ALERT SYSTEM
# ==========================================
def send_telegram_alert(bot_token: str, chat_id: str, message: str):
    """Sends a Markdown alert to Telegram. Fails silently if offline to protect local operation."""
    if not bot_token or not chat_id:
        return
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": "🚨 *NutriNova LoRa Alert* 🚨\n\n" + message,
        "parse_mode": "Markdown"
    }
    try:
        requests.post(url, json=payload, timeout=2)
    except Exception:
        pass


# ==========================================
# 5. SIDEBAR: SERIAL LINK & DYNAMIC CROPS
# ==========================================
if "is_running" not in st.session_state:
    st.session_state.is_running = False
if "last_alert_time" not in st.session_state:
    st.session_state.last_alert_time = 0

if "crop_profiles" not in st.session_state:
    st.session_state.crop_profiles = {
        "Groundnuts": {"temp_limit": 35.0, "soil_dry": 25, "soil_wet": 85, "gas": 1500},
        "Tomatoes": {"temp_limit": 32.0, "soil_dry": 40, "soil_wet": 80, "gas": 1200},
        "Millets": {"temp_limit": 38.0, "soil_dry": 15, "soil_wet": 90, "gas": 1800}
    }

st.sidebar.image("https://cdn-icons-png.flaticon.com/512/1892/1892747.png", width=60)
st.sidebar.title("⚙️ NutriNova Hub")

com_port = st.sidebar.text_input(
    "Base Station COM Port",
    value="COM3",
    help="Check Windows Device Manager (e.g., COM3) or /dev/ttyUSB0 on Linux/Mac"
)

st.sidebar.subheader("🌱 Dynamic Crop Profile")
selected_crop = st.sidebar.selectbox("Active Crop Type", list(st.session_state.crop_profiles.keys()))
profile = st.session_state.crop_profiles[selected_crop]

# Add / Remove Custom Crop Profiles
with st.sidebar.expander("🛠️ Manage Crop Profiles"):
    st.markdown("**➕ Add New Crop**")
    new_crop_name = st.text_input("Crop Name (e.g., Spinach)")
    new_temp = st.number_input("Max Temp (°C)", value=30.0, step=1.0)
    new_dry = st.number_input("Soil Dry Alert (%)", value=30, step=1)
    new_wet = st.number_input("Soil Waterlog Alert (%)", value=80, step=1)
    new_gas = st.number_input("VOC Spoilage Alert (ADC)", value=1200, step=50)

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
    if st.button("Delete Selected Crop", use_container_width=True):
        if len(st.session_state.crop_profiles) > 1:
            del st.session_state.crop_profiles[crop_to_remove]
            st.rerun()
        else:
            st.error("Cannot delete the last remaining crop profile.")

st.sidebar.subheader("📱 Telegram Notifications")
tg_token = st.sidebar.text_input("Bot Token (Optional)", type="password")
tg_chat_id = st.sidebar.text_input("Chat ID (Optional)")

col_start, col_stop = st.sidebar.columns(2)
if col_start.button("▶️ Start Link", use_container_width=True):
    st.session_state.is_running = True
if col_stop.button("⏹️ Stop Link", use_container_width=True):
    st.session_state.is_running = False

st.sidebar.markdown("---")
st.sidebar.caption("ℹ️ In LoRa mode, press **Physical Button 2** on the Field Node to mute the local buzzer.")
if st.sidebar.button("🗑️ Clear Database", use_container_width=True):
    conn.execute("DELETE FROM telemetry")
    conn.commit()
    st.sidebar.success("Database cleared.")


# ==========================================
# 6. AGRONOMIC LOGIC & VISUALIZATION HELPERS
# ==========================================
def calculate_vpd(temp: float, hum: float) -> float:
    """Calculates Vapor Pressure Deficit (kPa) using the Tetens equation."""
    if temp == 0 and hum == 0:
        return 0.0
    vp_sat = 0.61078 * math.exp((17.27 * temp) / (temp + 237.3))
    return round(vp_sat - (vp_sat * (hum / 100.0)), 2)


def predict_plant_condition(temp: float, hum: float, gas: int, soil: int, vpd: float, light: int) -> Tuple[str, str, str]:
    """
    Agronomic heuristic engine combining active Crop Profile limits with 4-pin LM393 light intensity.
    """
    if soil < profile["soil_dry"]:
        return ("Severe Moisture Deficit", "High", "Root zone depleted. Trigger drip irrigation immediately.")
    elif soil > profile["soil_wet"] and gas > profile["gas"]:
        return ("Waterlogging & Root Rot Risk", "Critical", "Anaerobic root decomposition detected. Cease irrigation.")
    elif temp > profile["temp_limit"] and light > 75:
        return ("Solar Heat Scorch", "High", "Intense direct sunlight & high heat. Deploy physical shade netting.")
    elif temp > profile["temp_limit"] and light < 20:
        return ("Enclosed Thermal Buildup", "High", "High heat detected in dark/storage space. Open vents immediately.")
    elif vpd > 2.0 or temp > profile["temp_limit"]:
        return ("Canopy Thermal / VPD Stress", "High", "High VPD forcing stomatal closure. Deploy shade nets or misting.")
    elif hum > 82.0 and gas > profile["gas"]:
        return ("Fungal Foliar Hazard", "Moderate", "High humidity and VOCs promote fungal spread. Improve canopy airflow.")
    elif gas > profile["gas"]:
        return ("VOC / Spoilage Hazard", "Critical", "Elevated decomposition gases detected. Inspect produce immediately.")
    else:
        return ("Optimal Growth Conditions", "Nominal", "Microclimate balanced. Maintain standard fertigation schedule.")


def get_gauge(val, title, r_max, t_warn, t_crit, color, reverse=False):
    """Generates color-zoned Plotly gauge indicators synced to active crop limits."""
    steps = [
        {'range': [0, t_warn], 'color': "#bbf7d0" if not reverse else "#fecaca"},
        {'range': [t_warn, t_crit], 'color': "#fef08a"},
        {'range': [t_crit, r_max], 'color': "#fecaca" if not reverse else "#bbf7d0"}
    ]
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=val, title={'text': title, 'font': {'size': 16, 'color': 'white'}},
        gauge={
            'axis': {'range': [0, r_max]}, 'bar': {'color': color}, 'steps': steps,
            'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': t_warn if reverse else t_crit}
        }
    ))
    fig.update_layout(height=240, margin=dict(l=10, r=10, t=40, b=10), paper_bgcolor='rgba(0,0,0,0)', font={'color': 'white'})
    return fig


# ==========================================
# 7. UI PLACEHOLDERS (ZERO-FLICKER LAYOUT)
# ==========================================
st.title("🌱 NutriNova: Edge-AI Autonomous Monitor (LoRa 433 MHz)")
st.caption(f"Active Crop Profile: **{selected_crop}** | Receiver Port: **{com_port}** | Sensor Mode: 4-Pin LM393 AO + LoRa SF10")
connection_status = st.empty()

# Two rows of 4 KPI cards
r1c1, r1c2, r1c3, r1c4 = st.columns(4)
met_soil, met_temp, met_hum, met_light = r1c1.empty(), r1c2.empty(), r1c3.empty(), r1c4.empty()

r2c1, r2c2, r2c3, r2c4 = st.columns(4)
met_vpd, met_gas, met_ai, met_rssi = r2c1.empty(), r2c2.empty(), r2c3.empty(), r2c4.empty()

st.markdown("---")
advisory_banner = st.empty()

# 3 Live Gauges
cg1, cg2, cg3 = st.columns(3)
with cg1: gauge_soil_slot = st.empty()
with cg2: gauge_temp_slot = st.empty()
with cg3: gauge_gas_slot = st.empty()

st.markdown("---")
chart_trend_slot = st.empty()

with st.expander("📊 View & Export SQL Database Log", expanded=False):
    table_slot = st.empty()
    download_slot = st.empty()


def render_ui(soil, temp, hum, light, vpd, gas, rssi, ai_prob, status, risk, advice):
    """Pushes processed telemetry, ML risk, and charts into pre-allocated UI slots."""
    # Row 1 KPIs
    met_soil.metric("Soil Moisture", f"{soil} %", delta="Volumetric")
    met_temp.metric("Canopy Temp", f"{temp:.1f} °C")
    met_hum.metric("Rel. Humidity", f"{hum:.0f} %")
    light_state = "Direct Sun" if light > 75 else ("Ambient Light" if light > 25 else "Shade / Dark")
    met_light.metric("Solar Light (LM393)", f"{light} %", delta=light_state)

    # Row 2 KPIs
    met_vpd.metric("VPD Index", f"{vpd} kPa", delta="Stress" if vpd > 1.6 else "Optimal", delta_color="inverse")
    met_gas.metric("Gas (VOC)", f"{gas} ADC", delta="Alert" if gas > profile["gas"] else "Clear", delta_color="inverse")
    met_ai.metric("AI Stress Risk", f"{ai_prob}%", delta="High Risk" if ai_prob > 50 else "Safe",
                  delta_color="inverse" if ai_prob > 50 else "normal")
    rssi_label = "Strong" if rssi > -90 else ("Fair" if rssi > -110 else "Weak")
    met_rssi.metric("LoRa Signal", f"{rssi} dBm", delta=rssi_label)

    # Agronomic Advisory Banner
    if risk == "Nominal":
        advisory_banner.success(f"**Status: {status}** | 📌 {advice}")
    elif risk == "Moderate":
        advisory_banner.warning(f"**Warning: {status}** | ⚠️ {advice}")
    else:
        advisory_banner.error(f"**CRITICAL ALERT: {status}** | 🚨 {advice}")

    # Update Gauges
    ts_key = time.time()
    gauge_soil_slot.plotly_chart(
        get_gauge(soil, "Soil Moisture (%)", 100, profile["soil_dry"], profile["soil_wet"], "#0284c7", reverse=True),
        use_container_width=True, key=f"s_{ts_key}"
    )
    gauge_temp_slot.plotly_chart(
        get_gauge(temp, "Temperature (°C)", 50, 30, profile["temp_limit"], "#f97316"),
        use_container_width=True, key=f"t_{ts_key}"
    )
    gauge_gas_slot.plotly_chart(
        get_gauge(gas, "VOC Gases (ADC)", 4095, profile["gas"] - 300, profile["gas"], "#f43f5e"),
        use_container_width=True, key=f"g_{ts_key}"
    )

    # Query last 100 SQLite records for the live trend chart and table
    df = pd.read_sql_query("SELECT * FROM telemetry ORDER BY rowid DESC LIMIT 100", conn)
    if not df.empty:
        df_plot = df.iloc[::-1]
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        fig.add_trace(go.Scatter(x=df_plot["timestamp"], y=df_plot["soil"], name="Soil (%)", line=dict(color="#0284c7")), secondary_y=False)
        fig.add_trace(go.Scatter(x=df_plot["timestamp"], y=df_plot["temp"], name="Temp (°C)", line=dict(color="#f97316")), secondary_y=False)
        fig.add_trace(go.Scatter(x=df_plot["timestamp"], y=df_plot["light"], name="Light (%)", line=dict(color="#eab308", dash="dash")), secondary_y=False)
        fig.add_trace(go.Scatter(x=df_plot["timestamp"], y=df_plot["gas"], name="Gas (ADC)", line=dict(color="#f43f5e", dash="dot")), secondary_y=True)

        fig.update_layout(height=320, margin=dict(l=10, r=10, t=35, b=10), template="plotly_dark",
                          title="SQL Database Multi-Sensor Telemetry Trends")
        fig.update_yaxes(title_text="Soil (%) / Temp (°C) / Light (%)", secondary_y=False)
        fig.update_yaxes(title_text="Gas (ADC)", secondary_y=True)

        chart_trend_slot.plotly_chart(fig, use_container_width=True, key=f"ch_{ts_key}")
        table_slot.dataframe(df, use_container_width=True, hide_index=True)

        csv_bytes = df.to_csv(index=False).encode("utf-8")
        download_slot.download_button(
            label="📥 Download Telemetry Log (CSV)",
            data=csv_bytes,
            file_name=f"nutrinova_lora_log_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            mime="text/csv",
            key=f"dl_{ts_key}"
        )


# ==========================================
# 8. MAIN LORA USB SERIAL TELEMETRY LOOP
# ==========================================
if st.session_state.is_running:
    ser = None
    try:
        # Open Serial port once outside the loop so the ESP32 does not reboot each cycle
        ser = serial.Serial(com_port, 115200, timeout=5)
        time.sleep(2)
        ser.reset_input_buffer()
        connection_status.info(f"📡 Listening on {com_port} for 433 MHz LoRa packets...")

        while st.session_state.is_running:
            raw_line = ser.readline().decode("utf-8", errors="ignore").strip()

            if not raw_line:
                connection_status.warning(f"⏳ Waiting for LoRa packet on {com_port}... Ensure Field Node is powered on.")
                continue

            if not (raw_line.startswith("{") and raw_line.endswith("}")):
                continue

            try:
                data = json.loads(raw_line)
            except json.JSONDecodeError:
                continue

            rssi_val = int(data.get("rssi", -120))

            # Check if Field Node is in Standby Mode (waiting for Button 1)
            if str(data.get("broadcasting", True)).lower() == "false":
                connection_status.warning(
                    f"⏳ LoRa Connected (RSSI: {rssi_val} dBm). Press **Physical Button 1** on the Field Node to start telemetry."
                )
                continue

            # Extract live sensor telemetry
            temp_val = float(data.get("temperature", 0.0))
            hum_val = float(data.get("humidity", 0.0))
            gas_val = int(data.get("gas_adc", 0))
            soil_val = int(data.get("soil_moisture", 0))
            light_val = int(data.get("light_percent", 0))
            connection_status.success(f"✅ Receiving Live 433 MHz LoRa Telemetry via {com_port} (RSSI: {rssi_val} dBm)")

            # Process agronomic heuristics & Random Forest ML prediction
            vpd_val = calculate_vpd(temp_val, hum_val)
            status, risk, advice = predict_plant_condition(temp_val, hum_val, gas_val, soil_val, vpd_val, light_val)
            ai_prob = int(ai_model.predict_proba([[temp_val, hum_val, gas_val, soil_val, vpd_val]])[0][1] * 100)

            # Save to SQLite database
            timestamp = datetime.now().strftime("%H:%M:%S")
            conn.execute("INSERT INTO telemetry VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (timestamp, temp_val, hum_val, gas_val, soil_val, light_val, vpd_val, rssi_val, status, risk))
            conn.commit()

            # Telegram Alert with 5-minute (300s) anti-spam cooldown
            if risk == "Critical" or ai_prob > 85:
                if time.time() - st.session_state.last_alert_time > 300:
                    msg = (f"*Crop:* {selected_crop}\n*Status:* {status}\n"
                           f"*AI Risk:* {ai_prob}%\n*LoRa RSSI:* {rssi_val} dBm\n*Action:* {advice}")
                    send_telegram_alert(tg_token, tg_chat_id, msg)
                    st.session_state.last_alert_time = time.time()

            render_ui(soil_val, temp_val, hum_val, light_val, vpd_val, gas_val, rssi_val, ai_prob, status, risk, advice)

    except serial.SerialException:
        connection_status.error(
            f"❌ Could not open **{com_port}**. Verify the Base Station USB cable and close the Arduino Serial Monitor."
        )
        st.session_state.is_running = False
    finally:
        if ser is not None and ser.is_open:
            ser.close()

# Static display of last recorded row when paused
elif len(pd.read_sql_query("SELECT * FROM telemetry LIMIT 1", conn)) > 0:
    connection_status.warning("⏸️ Telemetry Paused. Displaying last recorded LoRa DB snapshot.")
    last = pd.read_sql_query("SELECT * FROM telemetry ORDER BY rowid DESC LIMIT 1", conn).iloc[0]
    prob = int(ai_model.predict_proba([[last['temp'], last['hum'], last['gas'], last['soil'], last['vpd']]])[0][1] * 100)
    render_ui(last['soil'], last['temp'], last['hum'], last['light'], last['vpd'], last['gas'],
              last['rssi'], prob, last['status'], last['risk'], "System Paused.")

else:
    connection_status.info("Connect your Base Station ESP32 via USB, select its COM port, and click **Start Link**.")