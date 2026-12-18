@echo off
rem Start the SamFinder web interface and open it in the browser.
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m samfinder serve
