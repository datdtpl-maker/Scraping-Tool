@echo off
chcp 65001 > nul
title Derm Keyword Hunter - Web LAN Server (Port 8080)
cd /d "%~dp0"

echo ========================================================
echo    Derm Keyword Hunter - AI Gemini & SQLite (LAN Web)
echo ========================================================
echo.
echo Dang khoi dong Web Server tren cong 8080...
echo May tinh khac chung mang LAN co the truy cap qua:
echo   - http://shopeepc:8080
echo.
timeout /t 2 > nul
start http://localhost:8080
python web_server.py --port 8080
pause
