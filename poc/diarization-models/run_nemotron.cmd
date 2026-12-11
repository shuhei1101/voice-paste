@echo off
chcp 65001 > nul
cd /d C:\Users\shuhe\tmp\vp-poc-376-lib
set PYTHONUTF8=1
set HF_HUB_DISABLE_TELEMETRY=1
nemotron-venv\Scripts\python.exe -u worker_nemotron.py result_nemotron.json
