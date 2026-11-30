@echo off
chcp 65001 > nul
title Mở Cổng 8080 Tường Lửa Windows Cho Điện Thoại
cd /d "%~dp0"

echo ========================================================
echo    Mở Cổng 8080 Cho Điện Thoại & Máy Trạm Trong LAN
echo ========================================================
echo.
echo Đang yêu cầu quyền Administrator để mở cổng tường lửa...
powershell -Command "Start-Process powershell -ArgumentList '-NoProfile -ExecutionPolicy Bypass -Command netsh advfirewall firewall add rule name=\"DermKeywordHunter_8080\" dir=in action=allow protocol=TCP localport=8080; Set-NetConnectionProfile -InterfaceAlias Ethernet -NetworkCategory Private -ErrorAction SilentlyContinue; Write-Host \"`n[OK] DA MO CONG 8080 TREN TUONG LUA THANH CONG!`n`nDien thoai hay truy cap bang IP: http://192.168.1.67:8080`n\"; pause' -Verb RunAs"
