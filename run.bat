@echo off
chcp 65001 >nul
cls
echo [資訊] 開始執行 AI 影片批次處理...

:: 1. 自動啟用虛擬環境
if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
) else if exist "..\venv\Scripts\activate.bat" (
    call ..\venv\Scripts\activate.bat
)

set PYTHONIOENCODING=utf-8

:: 2. 開啟 GUI 選單
python gui_app.py

:: 🔴 使用者按 X 時，gui_app.py 回傳 99 (neq 0)，直接終止程序
if %errorlevel% neq 0 (
    echo [提示] 已取消執行。
    pause
    exit /b
)

:: 3. 只有按下「開始生成影片」(回傳 0) 才會跑這行
python run.py

if %errorlevel% neq 0 (
    echo [錯誤] 執行過程發生錯誤，請檢查上方訊息！
    pause
    exit /b %errorlevel%
)

echo [成功] 全部處理完成！
pause