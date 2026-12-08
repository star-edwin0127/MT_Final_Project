@echo off
setlocal
cd /d "%~dp0.."

if not exist "member_b\.venv\Scripts\python.exe" (
    echo Creating a separate Python environment for Member B...
    py -3 -m venv "member_b\.venv"
    if errorlevel 1 goto :failed
)

echo Installing Member B dependencies...
"member_b\.venv\Scripts\python.exe" -m pip install -r "member_b\requirements.txt"
if errorlevel 1 goto :failed

if not exist "member_b\.env" (
    copy "member_b\.env.example" "member_b\.env" >nul
)

echo Starting CarePlate photo recognition...
echo For AI recognition, set GEMINI_API_KEY in member_b\.env.
"member_b\.venv\Scripts\python.exe" -m streamlit run "member_b\food_recognition.py" --browser.gatherUsageStats false
if errorlevel 1 goto :failed
exit /b 0

:failed
echo Setup failed. Install Python 3.12 and follow member_b\README.md.
pause
exit /b 1
