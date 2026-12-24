import streamlit as st
import requests
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime

st.set_page_config(
    page_title="NutriNova - Precision Soil & Crop Monitor",
    page_icon="🌱",
    layout="wide"
)

# Persistent Session State
if "history" not in st.session_state:
    st.session_state.history = pd.DataFrame(
        columns=["timestamp", "temperature", "humidity", "gas_adc", "soil_moisture", "status", "risk_level"]
    )

# Sidebar Setup (This will now stay stable and stop flickering!)
st.sidebar.title("⚙️ Agronomic Parameters")
esp32_ip = st.sidebar.text_input("ESP32 IP Address", value="192.168.0.117")
poll_interval = st.sidebar.slider("Polling Frequency (seconds)", 1, 10, 2)

st.sidebar.markdown("---")
st.sidebar.subheader("Threshold Calibration")
temp_limit = st.sidebar.slider("Thermal Stress Limit (°C)", 28.0, 42.0, 35.0)
soil_dry_thresh = st.sidebar.slider("Drought / Irrigation Trigger (%)", 10, 40, 25)
soil_waterlog_thresh = st.sidebar.slider("Waterlogging Limit (%)", 70, 95, 85)
gas_limit = st.sidebar.slider("MQ-135 Spoilage/VOC Limit", 1000, 3000, 1500)

auto_refresh = st.sidebar.checkbox("Auto Refresh Dashboard", value=True)

# Diagnostic Decision Engine
def predict_plant_condition(temp, hum, gas, soil):
    if soil < soil_dry_thresh:
        return (
            "Severe Moisture Deficit (Drought Stress)",
            "High",
            "Root zone moisture depleted. Trigger drip irrigation immediately. Avoid foliar or chemical fertilizer application until soil is hydrated."
        )
    elif soil > soil_waterlog_thresh and gas > gas_limit:
        return (
            "Waterlogging & Root Rot Risk",
            "Critical",
            "Excess moisture combined with VOC emission indicates anaerobic root decomposition. Cease irrigation and improve bed drainage."
        )
    elif temp > temp_limit:
        return (
            "Canopy Thermal Stress",
            "High",
            "High temperatures cause stomatal closure. Deploy shade nets or overhead misting; defer fertilizer application until temperatures cool."
        )
    elif hum > 82.0 and gas > gas_limit:
        return (
            "Fungal Foliar Hazard",
            "Moderate",
            "Sustained high humidity with elevated VOCs promotes fungal foliar spread. Improve plant canopy airflow."
        )
    else:
        return (
            "Optimal Growth Conditions",
            "Nominal",
            "Microclimate and soil moisture levels are balanced. Plant nutrient assimilation is nominal; maintain standard fertigation schedule."
        )

# Main Page Header
st.title("🌱 NutriNova: Precision Crop & Quality Monitor")
st.caption("Live edge telemetry streamed from ESP-WROOM-32 MCU Module V1.1")

# ---------------------------------------------------------
# FRAGMENT: Only this function will auto-refresh!
# ---------------------------------------------------------
# Set the refresh rate based on the sidebar toggle
refresh_rate = poll_interval if auto_refresh else None

@st.fragment(run_every=refresh_rate)
def live_telemetry_dashboard():
    # Telemetry Retrieval
    temp_val, hum_val, gas_val, soil_val = 0.0, 0.0, 0, 0
    connected = False

    try:
        response = requests.get(f"http://{esp32_ip}/api/data", timeout=2)
        if response.status_code == 200:
            data = response.json()
            temp_val = float(data.get("temperature", 0.0))
            hum_val = float(data.get("humidity", 0.0))
            gas_val = int(data.get("gas_adc", 0))
            soil_val = int(data.get("soil_moisture", 0))
            connected = True
    except Exception:
        connected = False

    if not connected:
        st.sidebar.error(f"Cannot connect to ESP32 at http://{esp32_ip}/api/data")
        st.info("Displaying standby test data while attempting to reconnect...")
        temp_val, hum_val, gas_val, soil_val = 27.5, 54.0, 680, 45

    # Evaluate Prediction
    status, risk, advice = predict_plant_condition(temp_val, hum_val, gas_val, soil_val)

    # Append to History Log
    new_row = {
        "timestamp": datetime.now().strftime("%H:%M:%S"),
        "temperature": temp_val,
        "humidity": hum_val,
        "gas_adc": gas_val,
        "soil_moisture": soil_val,
        "status": status,
        "risk_level": risk
    }
    st.session_state.history = pd.concat([st.session_state.history, pd.DataFrame([new_row])], ignore_index=True).tail(30)

    # Top KPI Metric Cards
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Soil Moisture", f"{soil_val} %", delta="Volumetric")
    m2.metric("Canopy Temp", f"{temp_val:.1f} °C", delta="Live")
    m3.metric("Relative Humidity", f"{hum_val:.0f} %", delta="Ambient")
    m4.metric("Plant Health State", status, delta=risk, delta_color="inverse" if risk != "Nominal" else "normal")

    st.markdown("---")

    # Action Advisory Box
    if risk == "Nominal":
        st.success(f"**Field Status: {status}**\n\n📌 **Agronomic Advisory:** {advice}")
    elif risk == "Moderate":
        st.warning(f"**Field Warning: {status}**\n\n⚠️ **Agronomic Advisory:** {advice}")
    else:
        st.error(f"**Critical Alert: {status}**\n\n🚨 **Agronomic Advisory:** {advice}")

    # Visuals: Dual Gauges and Telemetry Trends
    col_gauge1, col_gauge2, col_chart = st.columns([1, 1, 2])

    with col_gauge1:
        st.subheader("Soil Moisture")
        fig_soil = go.Figure(go.Indicator(
            mode="gauge+number",
            value=soil_val,
            title={'text': "Moisture (%)"},
            gauge={
                'axis': {'range': [0, 100]},
                'bar': {'color': "#0284c7"},
                'steps': [
                    {'range': [0, soil_dry_thresh], 'color': "#fecaca"},
                    {'range': [soil_dry_thresh, soil_waterlog_thresh], 'color': "#bbf7d0"},
                    {'range': [soil_waterlog_thresh, 100], 'color': "#fed7aa"}
                ],
                'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': soil_dry_thresh}
            }
        ))
        fig_soil.update_layout(height=260, margin=dict(l=15, r=15, t=30, b=15))
        st.plotly_chart(fig_soil, use_container_width=True)

    with col_gauge2:
        st.subheader("Canopy Temp")
        fig_temp = go.Figure(go.Indicator(
            mode="gauge+number",
            value=temp_val,
            title={'text': "Temp (°C)"},
            gauge={
                'axis': {'range': [10, 50]},
                'bar': {'color': "#f97316"},
                'steps': [
                    {'range': [10, 20], 'color': "#e2e8f0"},
                    {'range': [20, 30], 'color': "#bbf7d0"},
                    {'range': [30, temp_limit], 'color': "#fef08a"},
                    {'range': [temp_limit, 50], 'color': "#fecaca"}
                ],
                'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': temp_limit}
            }
        ))
        fig_temp.update_layout(height=260, margin=dict(l=15, r=15, t=30, b=15))
        st.plotly_chart(fig_temp, use_container_width=True)

    with col_chart:
        st.subheader("Real-Time Telemetry Trends")
        if not st.session_state.history.empty:
            df = st.session_state.history
            fig_trend = go.Figure()
            fig_trend.add_trace(go.Scatter(x=df["timestamp"], y=df["soil_moisture"], mode="lines+markers", name="Soil (%)", line=dict(color="#0284c7", width=2)))
            fig_trend.add_trace(go.Scatter(x=df["timestamp"], y=df["temperature"], mode="lines+markers", name="Temp (°C)", line=dict(color="#f97316", width=2)))
            fig_trend.add_trace(go.Scatter(x=df["timestamp"], y=df["humidity"], mode="lines+markers", name="Humidity (%)", line=dict(color="#10b981", width=2)))
            fig_trend.update_layout(height=260, margin=dict(l=10, r=10, t=30, b=10), xaxis_title="Time", yaxis_title="Units")
            st.plotly_chart(fig_trend, use_container_width=True)

    with st.expander("Recent Telemetry Data Table"):
        st.dataframe(st.session_state.history.iloc[::-1], use_container_width=True)

# ---------------------------------------------------------
# Run the Fragment
# ---------------------------------------------------------
live_telemetry_dashboard()