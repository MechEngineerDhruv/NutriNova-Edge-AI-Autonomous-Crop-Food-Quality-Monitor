import streamlit as st
import requests
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import math
import time
from datetime import datetime
from typing import Tuple, Dict, Optional

# ==========================================
# 1. PAGE CONFIGURATION & STATE
# ==========================================
st.set_page_config(page_title="NutriNova - Precision Soil Monitor", page_icon="🌱", layout="wide")

if "history" not in st.session_state:
    st.session_state.history = pd.DataFrame(
        columns=["timestamp", "temperature", "humidity", "gas_adc", "soil_moisture", "vpd_kpa", "status", "risk_level"]
    )
if "is_running" not in st.session_state:
    st.session_state.is_running = False

# ==========================================
# 2. SIDEBAR CONTROL PANEL
# ==========================================
st.sidebar.title("⚙️ System Control")
esp32_ip = st.sidebar.text_input("ESP32 IP Address", value="192.168.0.117")
poll_interval = st.sidebar.slider("Polling Frequency (seconds)", 1, 10, 2)

col_start, col_stop = st.sidebar.columns(2)
if col_start.button("▶️ Start Link", use_container_width=True):
    st.session_state.is_running = True
if col_stop.button("⏹️ Stop Link", use_container_width=True):
    st.session_state.is_running = False

st.sidebar.markdown("---")
st.sidebar.subheader("Threshold Calibration")
temp_limit = st.sidebar.slider("Thermal Stress Limit (°C)", 28.0, 42.0, 35.0)
soil_dry_thresh = st.sidebar.slider("Drought / Irrigation Trigger (%)", 10, 40, 25)
soil_waterlog_thresh = st.sidebar.slider("Waterlogging Limit (%)", 70, 95, 85)
gas_limit = st.sidebar.slider("MQ-135 Spoilage/VOC Limit", 1000, 3000, 1500)

if st.sidebar.button("🗑️ Clear Recorded Data", use_container_width=True):
    st.session_state.history = st.session_state.history.iloc[0:0]

# --- HARDWARE CONTROL SECTION ---
st.sidebar.markdown("---")
st.sidebar.subheader("Hardware Control")
if st.sidebar.button("🔕 Remote Mute Buzzer", use_container_width=True):
    try:
        requests.get(f"http://{esp32_ip}/api/mute", timeout=2)
        st.sidebar.success("Buzzer muted remotely!")
    except Exception:
        st.sidebar.error("Failed to connect to ESP32 to mute buzzer.")


# ==========================================
# 3. LOGIC & CHART FUNCTIONS
# ==========================================
def calculate_vpd(temp: float, hum: float) -> float:
    if temp == 0 and hum == 0:
        return 0.0
    vp_sat = 0.61078 * math.exp((17.27 * temp) / (temp + 237.3))
    vp_act = vp_sat * (hum / 100.0)
    return round(vp_sat - vp_act, 2)


def predict_plant_condition(temp: float, hum: float, gas: int, soil: int, vpd: float) -> Tuple[str, str, str]:
    if soil < soil_dry_thresh:
        return ("Severe Moisture Deficit", "High", "Root zone depleted. Trigger drip irrigation immediately.")
    elif soil > soil_waterlog_thresh and gas > gas_limit:
        return ("Waterlogging & Root Rot Risk", "Critical", "Anaerobic root decomposition detected. Cease irrigation.")
    elif vpd > 2.0 or temp > temp_limit:
        return (
        "Canopy Thermal / VPD Stress", "High", "High VPD forcing stomatal closure. Deploy shade nets or misting.")
    elif hum > 82.0 and gas > gas_limit:
        return (
        "Fungal Foliar Hazard", "Moderate", "High humidity and VOCs promote fungal spread. Improve canopy airflow.")
    else:
        return (
        "Optimal Growth Conditions", "Nominal", "Microclimate balanced. Maintain standard fertigation schedule.")


@st.cache_data
def convert_df_to_csv(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode('utf-8')


def get_soil_gauge(val):
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=val, title={'text': "Moisture (%)", 'font': {'size': 16}},
        gauge={'axis': {'range': [0, 100]}, 'bar': {'color': "#0284c7"},
               'steps': [{'range': [0, soil_dry_thresh], 'color': "#fecaca"},
                         {'range': [soil_dry_thresh, soil_waterlog_thresh], 'color': "#bbf7d0"},
                         {'range': [soil_waterlog_thresh, 100], 'color': "#fed7aa"}],
               'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': soil_dry_thresh}}
    ))
    fig.update_layout(height=240, margin=dict(l=10, r=10, t=40, b=10))
    return fig


def get_vpd_gauge(val):
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=val, title={'text': "VPD (kPa)", 'font': {'size': 16}},
        gauge={'axis': {'range': [0, 3.0]}, 'bar': {'color': "#8b5cf6"},
               'steps': [{'range': [0, 0.4], 'color': "#e2e8f0"},
                         {'range': [0.4, 1.2], 'color': "#bbf7d0"},
                         {'range': [1.2, 1.6], 'color': "#fef08a"},
                         {'range': [1.6, 3.0], 'color': "#fecaca"}],
               'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': 1.6}}
    ))
    fig.update_layout(height=240, margin=dict(l=10, r=10, t=40, b=10))
    return fig


def get_gas_gauge(val):
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=val, title={'text': "VOC/Gas (ADC)", 'font': {'size': 16}},
        gauge={'axis': {'range': [0, 4095]}, 'bar': {'color': "#f43f5e"},
               'steps': [{'range': [0, gas_limit], 'color': "#bbf7d0"},
                         {'range': [gas_limit, 4095], 'color': "#fecaca"}],
               'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': gas_limit}}
    ))
    fig.update_layout(height=240, margin=dict(l=10, r=10, t=40, b=10))
    return fig


def get_trend_chart(df):
    # Added Secondary Y-Axis to prevent Gas values from flattening the Temp/Soil lines
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    if not df.empty:
        fig.add_trace(go.Scatter(x=df["timestamp"], y=df["soil_moisture"], mode="lines", name="Soil (%)",
                                 line=dict(color="#0284c7", width=2)), secondary_y=False)
        fig.add_trace(go.Scatter(x=df["timestamp"], y=df["temperature"], mode="lines", name="Temp (°C)",
                                 line=dict(color="#f97316", width=2)), secondary_y=False)
        fig.add_trace(go.Scatter(x=df["timestamp"], y=df["gas_adc"], mode="lines", name="Gas (ADC)",
                                 line=dict(color="#f43f5e", width=2, dash='dot')), secondary_y=True)

    fig.update_layout(height=300, margin=dict(l=10, r=10, t=40, b=10), title="Multi-Sensor Telemetry Trends",
                      template="plotly_white")
    fig.update_yaxes(title_text="Temp (°C) / Soil (%)", secondary_y=False)
    fig.update_yaxes(title_text="Gas (ADC)", secondary_y=True)
    return fig


# ==========================================
# 4. UI LAYOUT PLACEHOLDERS (st.empty)
# ==========================================
st.title("🌱 NutriNova: Precision Crop & Quality Monitor")
st.caption("Live edge telemetry streamed from NodeMCU ESP-32S Architecture")
connection_status = st.empty()

# Expanded to 6 KPI Metrics
m1_col, m2_col, m3_col, m4_col, m5_col, m6_col = st.columns(6)
metric_soil = m1_col.empty()
metric_temp = m2_col.empty()
metric_hum = m3_col.empty()
metric_vpd = m4_col.empty()
metric_gas = m5_col.empty()
metric_state = m6_col.empty()

st.markdown("---")
advisory_banner = st.empty()

# 3 Gauges Side-by-Side
col_g1, col_g2, col_g3 = st.columns(3)
with col_g1: gauge_soil_slot = st.empty()
with col_g2: gauge_vpd_slot = st.empty()
with col_g3: gauge_gas_slot = st.empty()

# Full width Trend Chart
st.markdown("---")
chart_trend_slot = st.empty()

with st.expander("📊 View & Export Raw Telemetry Data", expanded=False):
    table_slot = st.empty()
    download_slot = st.empty()


def render_dashboard_ui(soil, temp, hum, vpd, gas, status, risk, advice):
    metric_soil.metric("Soil Moisture", f"{soil} %", delta="Volumetric")
    metric_temp.metric("Canopy Temp", f"{temp:.1f} °C")
    metric_hum.metric("Rel. Humidity", f"{hum:.0f} %")
    metric_vpd.metric("VPD Index", f"{vpd} kPa", delta="Stress" if vpd > 1.6 else "Opt", delta_color="inverse")
    metric_gas.metric("Gas (VOC)", f"{gas} ADC", delta="Alert" if gas > gas_limit else "Clear", delta_color="inverse")
    metric_state.metric("Plant State", status, delta=risk, delta_color="inverse" if risk != "Nominal" else "normal")

    if risk == "Nominal":
        advisory_banner.success(f"**Field Status: {status}**\n\n📌 **Agronomic Advisory:** {advice}")
    elif risk == "Moderate":
        advisory_banner.warning(f"**Field Warning: {status}**\n\n⚠️ **Agronomic Advisory:** {advice}")
    else:
        advisory_banner.error(f"**Critical Alert: {status}**\n\n🚨 **Agronomic Advisory:** {advice}")

    gauge_soil_slot.plotly_chart(get_soil_gauge(soil), use_container_width=True, key=f"soil_{time.time()}")
    gauge_vpd_slot.plotly_chart(get_vpd_gauge(vpd), use_container_width=True, key=f"vpd_{time.time()}")
    gauge_gas_slot.plotly_chart(get_gas_gauge(gas), use_container_width=True, key=f"gas_{time.time()}")

    chart_trend_slot.plotly_chart(get_trend_chart(st.session_state.history), use_container_width=True,
                                  key=f"trend_{time.time()}")
    table_slot.dataframe(st.session_state.history.iloc[::-1], use_container_width=True, hide_index=True)

    with download_slot:
        if not st.session_state.history.empty:
            csv_data = convert_df_to_csv(st.session_state.history)
            st.download_button(
                label="📥 Download Telemetry Log (CSV)",
                data=csv_data,
                file_name=f"nutrinova_telemetry_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
                key=f"export_btn_{time.time()}"
            )


# ==========================================
# 5. MAIN TELEMETRY LOOP
# ==========================================
if st.session_state.is_running:
    connection_status.info("📡 Live Link Active. Polling ESP32...")

    while st.session_state.is_running:
        try:
            response = requests.get(f"http://{esp32_ip}/api/data", timeout=2)
            response.raise_for_status()
            data = response.json()

            # --- Checks Physical Button 2 (Standby state) on ESP32 ---
            is_broadcasting = data.get("broadcasting", True)
            if is_broadcasting == False or str(is_broadcasting).lower() == "false":
                connection_status.warning(
                    f"⏳ Connected to {esp32_ip}. Press Physical Button 2 on the ESP32 breadboard to start telemetry.")
                time.sleep(poll_interval)
                continue  # Skip charting and wait

            temp_val = float(data.get("temperature", 0.0))
            hum_val = float(data.get("humidity", 0.0))
            gas_val = int(data.get("gas_adc", 0))
            soil_val = int(data.get("soil_moisture", 0))
            connection_status.success(f"✅ Receiving Live Data from {esp32_ip}")

        except Exception:
            connection_status.error(f"❌ Connection to {esp32_ip} failed. Retrying...")
            temp_val, hum_val, gas_val, soil_val = 27.5, 54.0, 680, 45

        vpd_val = calculate_vpd(temp_val, hum_val)
        status, risk, advice = predict_plant_condition(temp_val, hum_val, gas_val, soil_val, vpd_val)

        new_row = pd.DataFrame([{
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "temperature": temp_val, "humidity": hum_val, "gas_adc": gas_val,
            "soil_moisture": soil_val, "vpd_kpa": vpd_val, "status": status, "risk_level": risk
        }])
        st.session_state.history = pd.concat([st.session_state.history, new_row], ignore_index=True).tail(50)

        render_dashboard_ui(soil_val, temp_val, hum_val, vpd_val, gas_val, status, risk, advice)
        time.sleep(poll_interval)

elif not st.session_state.history.empty:
    connection_status.warning("⏸️ Telemetry Paused. Displaying last known data.")
    latest = st.session_state.history.iloc[-1]
    _, risk, advice = predict_plant_condition(latest["temperature"], latest["humidity"], latest["gas_adc"],
                                              latest["soil_moisture"], latest["vpd_kpa"])
    render_dashboard_ui(latest["soil_moisture"], latest["temperature"], latest["humidity"], latest["vpd_kpa"],
                        latest["gas_adc"], latest["status"], risk, advice)
else:
    connection_status.info("Click 'Start Link' in the sidebar to begin receiving telemetry.")