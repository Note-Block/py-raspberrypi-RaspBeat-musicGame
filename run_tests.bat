@echo off
REM One-click run all Python tests.
cd /d "%~dp0"
python -m pytest -q
