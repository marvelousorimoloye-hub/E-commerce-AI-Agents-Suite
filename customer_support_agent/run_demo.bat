
@echo off
echo ================================================
echo    FlowDryft AI Support Demo Launcher
echo ================================================
echo.

:: Activate virtual environment
call n8n-langgraph-agent-env\Scripts\activate

echo Starting FastAPI Backend...
start "AI Agent Backend" cmd /k "python main.py"

echo Starting Demo Dashboard (Sales)...
start "Demo Dashboard" cmd /k "streamlit run demo_dashboard.py --server.port 8501"

echo Starting Production Monitoring Dashboard...
start "Monitoring Dashboard" cmd /k "streamlit run monitoring_dashboard.py --server.port 8502"

echo.
echo ================================================
echo All services launched!
echo.
echo 📍 Access Points:
echo   - Backend          → http://localhost:8000
echo   - Sales Demo       → http://localhost:8501
echo   - Monitoring       → http://localhost:8502
echo ================================================

pause