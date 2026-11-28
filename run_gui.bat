@echo off
setlocal
cd /d "%~dp0"

echo [Sudarshana] Launching LAN camera server and GUI Application...

if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
    set "PYTHON_EXE=%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    goto :launch
)

python -c "import cv2" >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    set "PYTHON_EXE=python"
    goto :launch
)

if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set "PYTHON_EXE=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    goto :launch
)
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    set "PYTHON_EXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    goto :launch
)

set "PYTHON_EXE=python"

:launch
:: Use start's working-directory option to avoid fragile nested cd quoting.
start "Sudarshana LAN Camera Server" /D "%~dp0" "%PYTHON_EXE%" lan_server.py
"%PYTHON_EXE%" gui_app.py %*
goto :eof
