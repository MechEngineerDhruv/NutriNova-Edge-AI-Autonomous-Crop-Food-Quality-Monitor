import streamlit as st
import requests
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime
from typing import Tuple, Dict, Optional

# --- Page Configuration ---
st.set_page_config(
    page_title="NutriNova - Precision Soil & Crop Monitor",
    page_icon="🌱",
    layout="wide"
)

# --- Persistent Session State ---
if "history" not in st.session_state:
    st.session_state.history = pd.DataFrame(
        columns=["timestamp", "temperature", "humidity", "gas_adc", "soil_moisture", "status", "risk_level"]
    )

# --- Sidebar Configuration ---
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


# --- Logic Functions ---
def predict_plant_condition(temp: float, hum: float, gas: int, soil: int) -> Tuple[str, str, str]:
    """Evaluates sensor telemetry against agronomic thresholds to determine plant health."""
    if soil < soil_dry_thresh:
        return (
            "Severe Moisture Deficit",
            "High",
            "Root zone depleted. Trigger drip irrigation immediately. Defer fertigation."
        )
    elif soil > soil_waterlog_thresh and gas > gas_limit:
        return (
            "Waterlogging & Root Rot Risk",
            "Critical",
            "Anaerobic root decomposition detected. Cease irrigation and improve drainage."
        )
    elif temp > temp_limit:
        return (
            "Canopy Thermal Stress",
            "High",
            "Stomatal closure risk. Deploy shade nets or overhead misting."
        )
    elif hum > 82.0 and gas > gas_limit:
        return (
            "Fungal Foliar Hazard",
            "Moderate",
            "High humidity and VOCs promote fungal spread. Improve canopy airflow."
        )
    else:
        return (
            "Optimal Growth Conditions",
            "Nominal",
            "Microclimate balanced. Maintain standard fertigation schedule."
        )


def fetch_telemetry(ip_address: str) -> Optional[Dict]:
    """Fetches real-time JSON telemetry from the NodeMCU ESP-32S."""
    try:
        response = requests.get(f"http://{ip_address}/api/data", timeout=2)
        response.raise_for_status()  # Raises an error for bad HTTP responses (e.g., 404, 500)
        return response.json()
    except requests.exceptions.RequestException:
        return None


# --- Main Page UI ---
st.title("🌱 NutriNova: Precision Crop & Quality Monitor")
st.caption("Live edge telemetry streamed from NodeMCU ESP-32S Architecture")

# Set the fragment refresh rate dynamically
refresh_rate = poll_interval if auto_refresh else None


@st.fragment(run_every=refresh_rate)
def render_live_dashboard():
    """Renders the data-dependent portion of the UI without reloading the whole page."""

    # 1. Fetch Data
    data = fetch_telemetry(esp32_ip)

    if data:
        temp_val = float(data.get("temperature", 0.0))
        hum_val = float(data.get("humidity", 0.0))
        gas_val = int(data.get("gas_adc", 0))
        soil_val = int(data.get("soil_moisture", 0))
    else:
        st.sidebar.error(f"Cannot connect to ESP32 at http://{esp32_ip}/api/data")
        st.info("Displaying standby test data while attempting to reconnect...")
        temp_val, hum_val, gas_val, soil_val = 27.5, 54.0, 680, 45

    # 2. Evaluate Diagnostics
    status, risk, advice = predict_plant_condition(temp_val, hum_val, gas_val, soil_val)

    # 3. Update History Log (Keep last 30 readings)
    new_record = pd.DataFrame([{
        "timestamp": datetime.now().strftime("%H:%M:%S"),
        "temperature": temp_val,
        "humidity": hum_val,
        "gas_adc": gas_val,
        "soil_moisture": soil_val,
        "status": status,
        "risk_level": risk
    }])
    st.session_state.history = pd.concat([st.session_state.history, new_record], ignore_index=True).tail(30)

    # 4. Render Top KPI Metrics
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Soil Moisture", f"{soil_val} %", delta="Volumetric")
    m2.metric("Canopy Temp", f"{temp_val:.1f} °C", delta="Live")
    m3.metric("Relative Humidity", f"{hum_val:.0f} %", delta="Ambient")
    m4.metric("Plant Health State", status, delta=risk, delta_color="inverse" if risk != "Nominal" else "normal")

    st.markdown("---")

    # 5. Render Action Advisory Banner
    if risk == "Nominal":
        st.success(f"**Field Status: {status}**\n\n📌 **Agronomic Advisory:** {advice}")
    elif risk == "Moderate":
        st.warning(f"**Field Warning: {status}**\n\n⚠️ **Agronomic Advisory:** {advice}")
    else:
        st.error(f"**Critical Alert: {status}**\n\n🚨 **Agronomic Advisory:** {advice}")

    # 6. Render Visualizations
    col_gauge1, col_gauge2, col_chart = st.columns([1, 1, 2])

    with col_gauge1:
        fig_soil = go.Figure(go.Indicator(
            mode="gauge+number",
            value=soil_val,
            title={'text': "Moisture (%)", 'font': {'size': 18}},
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
        fig_soil.update_layout(height=240, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig_soil, use_container_width=True)

    with col_gauge2:
        fig_temp = go.Figure(go.Indicator(
            mode="gauge+number",
            value=temp_val,
            title={'text': "Temp (°C)", 'font': {'size': 18}},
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
        fig_temp.update_layout(height=240, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig_temp, use_container_width=True)

    with col_chart:
        if not st.session_state.history.empty:
            df = st.session_state.history
            fig_trend = go.Figure()
            fig_trend.add_trace(
                go.Scatter(x=df["timestamp"], y=df["soil_moisture"], mode="lines+markers", name="Soil (%)",
                           line=dict(color="#0284c7", width=2)))
            fig_trend.add_trace(
                go.Scatter(x=df["timestamp"], y=df["temperature"], mode="lines+markers", name="Temp (°C)",
                           line=dict(color="#f97316", width=2)))
            fig_trend.add_trace(
                go.Scatter(x=df["timestamp"], y=df["humidity"], mode="lines+markers", name="Humidity (%)",
                           line=dict(color="#10b981", width=2)))
            fig_trend.update_layout(
                height=240,
                margin=dict(l=10, r=10, t=40, b=10),
                title="Real-Time Telemetry Trends",
                template="plotly_white",
                xaxis=dict(showgrid=False),
                yaxis=dict(showgrid=True, gridcolor='lightgray')
            )
            st.plotly_chart(fig_trend, use_container_width=True)

    with st.expander("📊 View Raw Telemetry Data Table"):
        st.dataframe(st.session_state.history.iloc[::-1], use_container_width=True, hide_index=True)


# --- Execute Fragment ---
render_live_dashboard()