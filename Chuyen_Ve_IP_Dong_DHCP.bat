@echo off
chcp 65001 > nul
title Chuyển Về IP Động DHCP Tự Động
cd /d "%~dp0"

echo ========================================================
echo    Khôi Phục IP Động DHCP Tự Động Cho Máy Tính
echo ========================================================
echo.
powershell -Command "Start-Process powershell -ArgumentList '-NoProfile -ExecutionPolicy Bypass -Command netsh interface ipv4 set address name=\"Ethernet\" dhcp; netsh interface ipv4 set dns name=\"Ethernet\" dhcp; Write-Host \"`n[OK] DA KHOI PHUC IP DONG DHCP THANH CONG!`n\"; pause' -Verb RunAs"
