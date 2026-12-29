@echo off
setlocal
cd /d "%~dp0"
python -B -m comfy_workflow_check gui
if errorlevel 1 pause
