@echo off
rem Run by Windows Task Scheduler ("SamFinder Daily"). Works without the web app open.
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m samfinder daily >> "data\logs\daily.log" 2>&1
