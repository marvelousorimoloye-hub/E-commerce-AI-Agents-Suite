# monitoring_dashboard.py
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import plotly.express as px
import gspread

st.set_page_config(page_title="AI Support Monitoring", layout="wide")
st.title("📊 Production Monitoring Dashboard")
st.markdown("**Real-time Workflow Performance**")

# Load Data
@st.cache_data(ttl=30)
def load_data():
    try:
        gc = gspread.service_account(filename="google-credentials.json")
        worksheet = gc.open("AI_Support_Logs").sheet1
        data = worksheet.get_all_records()
        df = pd.DataFrame(data)
        st.success("✅ Google Sheets Connected")
        return df
    except Exception as e:
        st.error(f"Google Sheets Error: {e}")
        return pd.DataFrame()

df = load_data()

if df.empty:
    st.warning("No data found yet.")
    st.stop()

# Clean column names
df.columns = [col.strip() for col in df.columns]

# Normalize Escalate
if 'Escalate' in df.columns:
    df['Escalate'] = df['Escalate'].astype(str).str.lower().map({
        'true': True, '1': True, 'yes': True,
        'false': False, '0': False, 'no': False
    }).fillna(False)

# Convert processing_time safely
if 'Processing Time' in df.columns:
    df['Processing Time'] = pd.to_numeric(df['Processing Time'], errors='coerce').fillna(0)

# ==================== METRICS ====================
col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Total Tickets", len(df))
with col2:
    auto_rate = round(100 * len(df[df.get('Escalate', pd.Series([False]*len(df))) == False]) / len(df), 1) if len(df) > 0 else 0
    st.metric("Auto-Resolution Rate", f"{auto_rate}%")
with col3:
    esc_rate = round(100 * len(df[df.get('Escalate', pd.Series([False]*len(df))) == True]) / len(df), 1) if len(df) > 0 else 0
    st.metric("Escalation Rate", f"{esc_rate}%")
with col4:
    avg_time = round(df.get('Processing Time', pd.Series([0.0])).mean(), 3)
    st.metric("Avg Processing Time", f"{avg_time}s")

# Charts
st.subheader("Decision Breakdown")
if 'Decision' in df.columns:
    fig = px.pie(df, names='Decision', title="Decision Distribution")
    st.plotly_chart(fig, use_container_width=True)

st.subheader("Recent Activity")
st.dataframe(df.sort_values(by='Timestamp', ascending=False).head(30) 
              if 'Timestamp' in df.columns else df.head(30), 
              use_container_width=True)

st.caption("Production Monitoring Dashboard | FlowDryft.ai")