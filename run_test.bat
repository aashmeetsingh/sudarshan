@echo off
setlocal
cd /d "%~dp0"

echo [Sudarshana] Launching automated test suite...

:: 1. Check Python 3.10 standard install path (where packages are installed)
if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" test.py %*
    goto :eof
)

:: 2. Check if default python on PATH has cv2
python -c "import cv2" >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    python test.py %*
    goto :eof
)

:: 3. Check Python 3.11 / 3.12
if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" test.py %*
    goto :eof
)
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" test.py %*
    goto :eof
)

:: Fallback
python test.py %*
goto :eof
