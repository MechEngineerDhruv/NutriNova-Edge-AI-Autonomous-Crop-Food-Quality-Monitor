import streamlit as st
import requests
import pandas as pd
import plotly.graph_objects as go
import math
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
        columns=["timestamp", "temperature", "humidity", "gas_adc", "soil_moisture", "vpd_kpa", "status", "risk_level"]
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


def calculate_vpd(temp: float, hum: float) -> float:
    """Calculates Vapor Pressure Deficit (VPD) in kPa using the Tetens equation."""
    if temp == 0 and hum == 0:
        return 0.0

    # Added the missing '*' before math.exp and before temp
    vp_sat = 0.61078 * math.exp((17.27 * temp) / (temp + 237.3))
    vp_act = vp_sat * (hum / 100.0)
    vpd = vp_sat - vp_act

    return round(vpd, 2)


def predict_plant_condition(temp: float, hum: float, gas: int, soil: int, vpd: float) -> Tuple[str, str, str]:
    """Evaluates sensor telemetry and VPD against agronomic thresholds."""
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


def fetch_telemetry(ip_address: str) -> Optional[Dict]:
    """Fetches real-time JSON telemetry from the NodeMCU ESP-32S."""
    try:
        response = requests.get(f"http://{ip_address}/api/data", timeout=2)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException:
        return None


@st.cache_data
def convert_df_to_csv(df: pd.DataFrame) -> bytes:
    """Converts the pandas dataframe to a CSV format for download."""
    return df.to_csv(index=False).encode('utf-8')


# --- Main Page UI ---
st.title("🌱 NutriNova: Precision Crop & Quality Monitor")
st.caption("Live edge telemetry streamed from NodeMCU ESP-32S Architecture")

refresh_rate = poll_interval if auto_refresh else None


@st.fragment(run_every=refresh_rate)
def render_live_dashboard():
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

    # 2. Advanced Analytics (VPD) & Diagnostics
    vpd_val = calculate_vpd(temp_val, hum_val)
    status, risk, advice = predict_plant_condition(temp_val, hum_val, gas_val, soil_val, vpd_val)

    # 3. Update History Log
    new_record = pd.DataFrame([{
        "timestamp": datetime.now().strftime("%H:%M:%S"),
        "temperature": temp_val,
        "humidity": hum_val,
        "gas_adc": gas_val,
        "soil_moisture": soil_val,
        "vpd_kpa": vpd_val,
        "status": status,
        "risk_level": risk
    }])
    st.session_state.history = pd.concat([st.session_state.history, new_record], ignore_index=True).tail(50)

    # 4. Render Top KPI Metrics (Now Includes VPD)
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Soil Moisture", f"{soil_val} %", delta="Volumetric")
    m2.metric("Canopy Temp", f"{temp_val:.1f} °C")
    m3.metric("Rel. Humidity", f"{hum_val:.0f} %")
    m4.metric("VPD (Stress Index)", f"{vpd_val} kPa", delta="High Stress" if vpd_val > 1.6 else "Optimal",
              delta_color="inverse")
    m5.metric("Plant State", status, delta=risk, delta_color="inverse" if risk != "Nominal" else "normal")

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
            title={'text': "Moisture (%)", 'font': {'size': 16}},
            gauge={'axis': {'range': [0, 100]}, 'bar': {'color': "#0284c7"},
                   'steps': [{'range': [0, soil_dry_thresh], 'color': "#fecaca"},
                             {'range': [soil_dry_thresh, soil_waterlog_thresh], 'color': "#bbf7d0"},
                             {'range': [soil_waterlog_thresh, 100], 'color': "#fed7aa"}],
                   'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': soil_dry_thresh}}
        ))
        fig_soil.update_layout(height=240, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig_soil, use_container_width=True)

    with col_gauge2:
        fig_temp = go.Figure(go.Indicator(
            mode="gauge+number",
            value=vpd_val,
            title={'text': "VPD (kPa)", 'font': {'size': 16}},
            gauge={'axis': {'range': [0, 3.0]}, 'bar': {'color': "#8b5cf6"},
                   'steps': [{'range': [0, 0.4], 'color': "#e2e8f0"},
                             {'range': [0.4, 1.2], 'color': "#bbf7d0"},
                             {'range': [1.2, 1.6], 'color': "#fef08a"},
                             {'range': [1.6, 3.0], 'color': "#fecaca"}],
                   'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': 1.6}}
        ))
        fig_temp.update_layout(height=240, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig_temp, use_container_width=True)

    with col_chart:
        if not st.session_state.history.empty:
            df = st.session_state.history
            fig_trend = go.Figure()
            fig_trend.add_trace(go.Scatter(x=df["timestamp"], y=df["soil_moisture"], mode="lines", name="Soil (%)",
                                           line=dict(color="#0284c7", width=2)))
            fig_trend.add_trace(go.Scatter(x=df["timestamp"], y=df["temperature"], mode="lines", name="Temp (°C)",
                                           line=dict(color="#f97316", width=2)))
            fig_trend.update_layout(height=240, margin=dict(l=10, r=10, t=40, b=10), title="Moisture & Temp Trends",
                                    template="plotly_white")
            st.plotly_chart(fig_trend, use_container_width=True)

    # 7. Data Logging & Export Section
    with st.expander("📊 View & Export Raw Telemetry Data"):
        st.dataframe(st.session_state.history.iloc[::-1], use_container_width=True, hide_index=True)
        csv_data = convert_df_to_csv(st.session_state.history)
        st.download_button(
            label="📥 Download Telemetry Log (CSV)",
            data=csv_data,
            file_name=f"nutrinova_telemetry_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            mime="text/csv",
        )


# --- Execute Fragment ---
render_live_dashboard()