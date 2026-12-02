@echo off
chcp 65001 >nul
title BM Education - YouTube Studio
cd /d "%~dp0\.."

if not exist ".venv\Scripts\python.exe" (
    echo [Lan dau chay] Dang tao moi truong ao .venv va cai dat thu vien...
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

echo ============================================================
echo   BM EDUCATION - YOUTUBE STUDIO ^& AUTO UPLOADER
echo   Dang khoi dong giao dien Web Studio (cong mac dinh 8787)...
echo ============================================================
".venv\Scripts\python.exe" main.py --serve --open-browser
pause
