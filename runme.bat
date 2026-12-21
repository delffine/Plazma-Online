@echo off
setlocal
title Customer Portal Launcher

set "ROOT=%~dp0"
set "VENV_PY=%ROOT%.venv\Scripts\python.exe"

cd /d "%ROOT%"
if not exist "%ROOT%requirements.txt" goto missing_requirements
if exist "%VENV_PY%" goto install_dependencies

echo Creating virtual environment...
where py >nul 2>nul
if not errorlevel 1 goto create_with_py
where python >nul 2>nul
if not errorlevel 1 goto create_with_python
goto missing_python

:create_with_py
py -3 -m venv "%ROOT%.venv"
if errorlevel 1 goto venv_failed
goto install_dependencies

:create_with_python
python -m venv "%ROOT%.venv"
if errorlevel 1 goto venv_failed
goto install_dependencies

:install_dependencies
echo Installing project and development dependencies...
"%VENV_PY%" -m pip install -r "%ROOT%requirements-dev.txt"
if errorlevel 1 goto install_failed

echo.
echo Starting app at http://127.0.0.1:8000
start "" powershell.exe -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:8000'"
"%VENV_PY%" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

echo.
echo Server stopped.
pause
exit /b 0

:missing_requirements
echo ERROR: requirements.txt was not found in the project folder.
echo Keep runme.bat in the project root folder.
goto failed

:missing_python
echo ERROR: Python 3 was not found.
echo Install Python 3, add it to PATH, and run this file again.
goto failed

:venv_failed
echo ERROR: Could not create the .venv virtual environment.
goto failed

:install_failed
echo ERROR: Could not install dependencies from requirements.txt.
echo Check your internet connection and try again.
goto failed

:failed
echo.
pause
exit /b 1
