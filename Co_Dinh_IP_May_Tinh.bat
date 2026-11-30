@echo off
chcp 65001 > nul
title Cố Định IP Máy Tính 192.168.1.67
cd /d "%~dp0"

echo ========================================================
echo    Cố Định IP Cho Máy Tính (Tránh Reboot Bị Nhảy IP)
echo ========================================================
echo.
echo IP muốn cố định:  192.168.1.67
echo Subnet Mask:      255.255.255.0
echo Default Gateway:  192.168.1.1
echo DNS Chính:        116.97.90.124
echo DNS Phụ:          8.8.8.8
echo.
echo Đang yêu cầu quyền Administrator để cài đặt...
powershell -Command "Start-Process powershell -ArgumentList '-NoProfile -ExecutionPolicy Bypass -Command netsh interface ipv4 set address name=\"Ethernet\" static 192.168.1.67 255.255.255.0 192.168.1.1; netsh interface ipv4 set dns name=\"Ethernet\" static 116.97.90.124; netsh interface ipv4 add dns name=\"Ethernet\" 8.8.8.8 index=2; Write-Host \"`n[OK] DA CO DINH IP 192.168.1.67 THANH CONG!`nTu nay khoi dong lai may tinh se luon giu nguyen IP nay.`n\"; pause' -Verb RunAs"
