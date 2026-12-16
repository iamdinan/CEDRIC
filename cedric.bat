@echo off
rem Starts Cedric. The first run also creates .venv and installs the packages.
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto run

python -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
    echo Cedric needs Python 3.11 or newer: https://www.python.org/downloads/
    goto failed
)
echo First run: setting up Cedric. This needs internet and can take a few minutes.
python -m venv .venv
if errorlevel 1 goto failed
.venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 (
    rmdir /s /q .venv
    echo Could not install the packages. Run this again to retry.
    goto failed
)

:run
.venv\Scripts\python run.py %*
exit /b

:failed
pause
exit /b 1
