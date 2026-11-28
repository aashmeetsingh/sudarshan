@echo off
setlocal
cd /d "%~dp0"

echo ========================================================
echo   [Sudarshana] Downloading Deep Learning Face Models
echo ========================================================
echo.

if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" download_models.py %*
    goto :done
)

python -c "import cv2" >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    python download_models.py %*
    goto :done
)

if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" download_models.py %*
    goto :done
)

python download_models.py %*

:done
echo.
pause
