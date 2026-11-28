@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Sudarshana Launcher

echo [Sudarshana] Finding Python with OpenCV and encryption support...
set "PYTHON_EXE="
for %%P in ("%LOCALAPPDATA%\Programs\Python\Python310\python.exe" "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" "%LOCALAPPDATA%\Programs\Python\Python312\python.exe") do (
  if not defined PYTHON_EXE if exist "%%~P" (
    "%%~P" -c "import cv2, cryptography" >nul 2>&1 && set "PYTHON_EXE=%%~P"
  )
)
if not defined PYTHON_EXE (
  where py >nul 2>&1
  if not errorlevel 1 py -3 -c "import cv2, cryptography" >nul 2>&1 && set "PYTHON_EXE=py"
)
if not defined PYTHON_EXE (
  where python >nul 2>&1
  if not errorlevel 1 python -c "import cv2, cryptography" >nul 2>&1 && set "PYTHON_EXE=python"
)
if not defined PYTHON_EXE (
  echo ERROR: No Python found with cv2 and cryptography installed.
  echo Install dependencies using: py -3.10 -m pip install -r requirements.txt
  pause
  exit /b 1
)

echo [Sudarshana] Starting LAN camera server...
if "%PYTHON_EXE%"=="py" (
  start "Sudarshana LAN Server" /D "%~dp0" cmd /k "py -3 lan_server.py"
) else if "%PYTHON_EXE%"=="python" (
  start "Sudarshana LAN Server" /D "%~dp0" cmd /k "python lan_server.py"
) else (
  start "Sudarshana LAN Server" /D "%~dp0" cmd /k ""%PYTHON_EXE%" lan_server.py"
)
timeout /t 2 /nobreak >nul

if exist "%~dp0cloudflared.exe" (
  echo [Sudarshana] Starting HTTPS tunnel. Read the https:// URL in its window.
  start "Sudarshana HTTPS Tunnel" /D "%~dp0" "%~dp0cloudflared.exe" tunnel --url http://localhost:8765
) else (
  echo WARNING: cloudflared.exe is missing; remote browser camera access needs HTTPS.
)

echo [Sudarshana] Starting desktop GUI...
if "%PYTHON_EXE%"=="py" (
  py -3 gui_app.py %*
) else if "%PYTHON_EXE%"=="python" (
  python gui_app.py %*
) else (
  "%PYTHON_EXE%" gui_app.py %*
)
if errorlevel 1 (
  echo [Sudarshana] GUI failed with exit code %ERRORLEVEL%.
  pause
)
