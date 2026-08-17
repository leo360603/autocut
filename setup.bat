@echo off
setlocal enabledelayedexpansion

echo ============================================
echo   Auto Setup - Short Video AI Editing Tool
echo ============================================
echo.

:: ---------------------------------------------
:: 0. Check winget (built in on Windows 10 1809+ / 11)
:: ---------------------------------------------
where winget >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] winget not found. Cannot auto-install.
    echo Please update "App Installer" from Microsoft Store,
    echo or follow the manual install steps in README.md instead.
    pause
    exit /b 1
)

:: ---------------------------------------------
:: 1. Check / install Python
:: ---------------------------------------------
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [SETUP] Python not found, installing...
    winget install --id Python.Python.3.11 -e --source winget --accept-package-agreements --accept-source-agreements
    set NEED_RESTART=1
) else (
    echo [OK] Python already installed.
)

:: ---------------------------------------------
:: 2. Check / install FFmpeg
:: ---------------------------------------------
where ffmpeg >nul 2>nul
if %errorlevel% neq 0 (
    echo [SETUP] FFmpeg not found, installing...
    winget install --id Gyan.FFmpeg -e --source winget --accept-package-agreements --accept-source-agreements
    set NEED_RESTART=1
) else (
    echo [OK] FFmpeg already installed.
)

:: ---------------------------------------------
:: 3. If just installed, PATH needs a fresh window
:: ---------------------------------------------
if defined NEED_RESTART (
    echo.
    echo ============================================
    echo   New software was installed. PATH needs a refresh.
    echo   Please CLOSE this window, then double-click
    echo   setup.bat again to continue.
    echo ============================================
    pause
    exit /b 0
)

:: ---------------------------------------------
:: 4. Verify both commands work
:: ---------------------------------------------
python --version >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] "python" command still not found.
    echo Please restart your computer and try again,
    echo or add Python to PATH manually, see README.md.
    pause
    exit /b 1
)

ffmpeg -version >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] "ffmpeg" command still not found.
    echo Please restart your computer and try again,
    echo or add ffmpeg\bin to PATH manually, see README.md.
    pause
    exit /b 1
)

echo [OK] Python and FFmpeg are ready.
echo.

:: ---------------------------------------------
:: 5. Create virtual environment
:: ---------------------------------------------
if not exist "venv\Scripts\activate.bat" (
    echo [SETUP] Creating virtual environment venv ...
    python -m venv venv
) else (
    echo [OK] Virtual environment venv already exists.
)

call venv\Scripts\activate.bat

:: ---------------------------------------------
:: 6. Install Python packages (includes torch, may take a while)
:: ---------------------------------------------
echo [SETUP] Installing required packages (first time may take a while)...
python -m pip install --upgrade pip
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [ERROR] Package install failed. Check the error above,
    echo or check your internet connection.
    pause
    exit /b 1
)

:: ---------------------------------------------
:: 7. Download offline translation model
:: ---------------------------------------------
echo [SETUP] Downloading offline translation model (one-time only)...
python download_model.py
if %errorlevel% neq 0 (
    echo [WARNING] Model download failed. You can re-run this script later,
    echo or run "python download_model.py" manually.
)

:: ---------------------------------------------
:: 8. Create input / output folders
:: ---------------------------------------------
if not exist "input" mkdir input
if not exist "output" mkdir output

echo.
echo ============================================
echo   Setup complete!
echo   Put your videos in the "input" folder,
echo   then double-click run.bat to start.
echo ============================================
pause
