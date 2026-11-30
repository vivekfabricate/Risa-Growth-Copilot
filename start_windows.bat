@echo off
cd /d "%~dp0"
echo Starting CampusFest Growth Center at http://localhost:8000  (close this window to stop it)
where py >/dev/null 2>nul
if %errorlevel%==0 (
  py -3 app.py
  goto end
)
where python >/dev/null 2>nul
if %errorlevel%==0 (
  python app.py
  goto end
)
echo Python 3.9 or newer was not found. Install it from python.org, then run this file again.
:end
pause
