@echo off
cd /d "%~dp0"
echo ========================================================
echo   Starting Florida Court Scraper FastAPI Service
echo   Listening on http://127.0.0.1:8500
echo   API Documentation: http://127.0.0.1:8500/docs
echo ========================================================
..\Court-Scraper\.venv\Scripts\python.exe -m florida_api.server
pause

