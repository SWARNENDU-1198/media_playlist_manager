@echo off
REM Starts the Flask backend in its own window, then the Streamlit frontend.
cd /d "%~dp0"
start "Playlist backend (Flask)" python backend\app.py
timeout /t 2 /nobreak >nul
python -m streamlit run frontend\app.py
