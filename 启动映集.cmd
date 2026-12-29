@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
python -c "import flask,psycopg2,bs4,requests" 2>nul
if errorlevel 1 python -m pip install -r requirements.txt
if errorlevel 1 goto end
echo http://127.0.0.1:5086/
python start.py --open
:end
pause
