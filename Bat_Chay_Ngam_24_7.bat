@echo off
chcp 65001 > nul
title Bat Che Do Chay Ngam 24/7 - Derm Keyword Hunter
cd /d "%~dp0"

echo ========================================================
echo    Derm Keyword Hunter - Kích Hoạt Chạy Ngầm 24/7
echo ========================================================
echo.
python manage_service.py install
echo.
echo ========================================================
echo [OK] Tool đã được thiết lập chạy ngầm vĩnh viễn:
echo   - Tự động bật lại khi khởi động máy tính.
echo   - Tự động phục hồi ngay lập tức nếu bị ngắt kết nối.
echo   - Không hiện cửa sổ đen cmd trên màn hình.
echo ========================================================
echo.
pause
