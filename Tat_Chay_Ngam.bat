@echo off
chcp 65001 > nul
title Tat Che Do Chay Ngam 24/7 - Derm Keyword Hunter
cd /d "%~dp0"

echo ========================================================
echo    Derm Keyword Hunter - Tắt Chạy Ngầm & Dừng Server
echo ========================================================
echo.
python manage_service.py stop
echo.
pause
