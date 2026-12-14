@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 汽水音乐自动看广告

echo ========================================
echo   汽水音乐自动看广告
echo ========================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    where py >nul 2>&1
    if errorlevel 1 (
        echo [错误] 未找到 Python，请先安装 Python 3.10+ 并勾选 Add to PATH
        pause
        exit /b 1
    )
    set "PY=py -3"
) else (
    set "PY=python"
)

set "ADB_DIR=%~dp0platform-tools"
if exist "%ADB_DIR%\adb.exe" set "PATH=%ADB_DIR%;%PATH%"

where adb >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 ADB，请把 platform-tools 放到本目录或加入 PATH
    pause
    exit /b 1
)

echo [检查] ADB 设备...
adb devices
echo.
adb get-state >nul 2>&1
if errorlevel 1 (
    echo [错误] 没有已连接的设备。请用手机 USB 连接并开启「USB 调试」，
    echo        或在模拟器里开启 ADB 调试后执行: adb connect 127.0.0.1:7555
    pause
    exit /b 1
)

%PY% -c "import cv2, numpy, rapidocr_onnxruntime" >nul 2>&1
if errorlevel 1 (
    echo [错误] OCR 依赖未安装，这是主通道，必须安装：
    echo        pip install -r requirements.txt
    pause
    exit /b 1
)

echo [启动] qishui_auto.py
echo 停止请按 Ctrl + C
echo.
rem 无缓冲：日志被重定向到文件时也能实时看到点击记录
set "PYTHONUNBUFFERED=1"
%PY% qishui_auto.py

echo.
echo 脚本已退出。
pause
