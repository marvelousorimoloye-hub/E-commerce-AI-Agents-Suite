#demo_dashboard.py
import streamlit as st
import requests
import time
from datetime import datetime
import pandas as pd
import plotly.express as px

st.set_page_config(page_title="FlowDryft AI Demo", layout="wide")
st.title("🔥 AI Intelligent Customer Support Agent")
st.markdown("**Live Demo** — LangGraph + n8n + Langfuse Observability")

# Sidebar
st.sidebar.header("Demo Controls")
ticket_id = st.sidebar.text_input("Ticket ID", value=f"TICKET-{int(time.time())}")
order_id = st.sidebar.text_input("Order ID", value="ORD-98765")
message = st.sidebar.text_area("Customer Message", 
    value="The jacket I ordered arrived with a big stain. Please send me a return label.", 
    height=140)

# Langfuse Project ID
LANGFUSE_PROJECT_ID = "cmqjm7hlx00cjad0hpu2lxeqq"   

if "history" not in st.session_state:
    st.session_state.history = []

if st.sidebar.button("🚀 Process Ticket", type="primary"):
    with st.spinner("AI Agent is processing..."):
        try:
            start_time = time.time()
            
            response = requests.post(
                "http://localhost:8000/process_ticket",
                json={"ticket_id": ticket_id, "message": message, "order_id": order_id},
                timeout=30
            )
            
            processing_time = round(time.time() - start_time, 2)
            
            if response.status_code == 200:
                result = response.json()
                
                st.success(f"✅ Processed in **{processing_time} seconds**")
                
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("Decision", result.get("decision", "N/A").upper())
                    st.metric("Escalated", "🔴 YES" if result.get("escalate") else "🟢 No")
                with col2:
                    st.metric("Ticket ID", result.get("ticket_id"))
                    st.metric("Order ID", result.get("order_id"))
                with col3:
                    st.metric("Processing Time", f"{processing_time}s")
                
                # Langfuse Trace
                if result.get("langfuse_trace_id") or result.get("trace_id"):
                    trace_id = result.get("langfuse_trace_id") or result.get("trace_id")
                    st.markdown(f"[🔍 View Full Langfuse Trace](https://cloud.langfuse.com/project/{LANGFUSE_PROJECT_ID}/traces/{trace_id})")
                
                st.subheader("📧 Customer Response")
                st.info(result.get("response"))
                
                if result.get("label_url"):
                    st.success(f"📦 [Download Return Label]({result.get('label_url')})")
                
                # Save to history
                st.session_state.history.append({
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                    "ticket_id": result.get("ticket_id"),
                    "decision": result.get("decision"),
                    "escalate": result.get("escalate", False),
                    "processing_time": processing_time
                })
                
        except Exception as e:
            st.error(f"Error: {e}")

# ==================== METRICS & CHARTS ====================
st.subheader("📊 Performance Overview")

if st.session_state.history:
    df = pd.DataFrame(st.session_state.history)
    
    col1, col2, col3 = st.columns(3)
    with col1:
        resolution_rate = round((len(df[df['escalate'] == False]) / len(df) * 100), 1) if len(df) > 0 else 0
        st.metric("Auto-Resolution Rate", f"{resolution_rate}%")
    with col2:
        escalation_rate = round((len(df[df['escalate'] == True]) / len(df) * 100), 1) if len(df) > 0 else 0
        st.metric("Escalation Rate", f"{escalation_rate}%")
    with col3:
        avg_time = round(df['processing_time'].mean(), 2) if not df.empty else 0
        st.metric("Avg Processing Time", f"{avg_time}s")
    
    # Decision Breakdown Pie Chart (Using Plotly)
    st.subheader("Decision Breakdown")
    decision_counts = df['decision'].value_counts()
    fig = px.pie(names=decision_counts.index, values=decision_counts.values, title="Decision Distribution")
    st.plotly_chart(fig, use_container_width=True)
    
    # Processing Time Trend
    st.subheader("Processing Time Trend")
    st.line_chart(df.set_index('timestamp')['processing_time'], use_container_width=True)
    
    st.subheader("Recent Tickets")
    st.dataframe(df, use_container_width=True)
    
    # Export Button
    if st.button("📥 Export History to CSV"):
        csv = df.to_csv(index=False).encode('utf-8')
        st.download_button(
            label="Download CSV File",
            data=csv,
            file_name=f"support_agent_history_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            mime="text/csv"
        )
    
else:
    st.info("Process some tickets using the sidebar to see live metrics and charts.")

st.caption("Demo by FlowDryft.ai | LangGraph + Groq + n8n + Langfuse")