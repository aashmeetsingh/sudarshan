@echo off
setlocal
cd /d "%~dp0"

echo [Sudarshana] Launching GUI Application...

if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" gui_app.py %*
    goto :eof
)

python -c "import cv2" >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    python gui_app.py %*
    goto :eof
)

if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" gui_app.py %*
    goto :eof
)
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" gui_app.py %*
    goto :eof
)

python gui_app.py %*
goto :eof
