@echo off
chcp 65001 > nul
title Kiem Tra Trang Thai Service - Derm Keyword Hunter
cd /d "%~dp0"

python manage_service.py status
pause
