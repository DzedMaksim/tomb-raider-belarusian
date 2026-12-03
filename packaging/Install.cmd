@echo off
setlocal
chcp 65001 >nul
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>&1
if not errorlevel 1 (
  py -3 -X utf8 "%~dp0installer.py" --update
  goto :result
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>&1
if not errorlevel 1 (
  python -X utf8 "%~dp0installer.py" --update
  goto :result
)
echo Python 3.11 or newer is required: https://www.python.org/downloads/windows/
pause
exit /b 1
:result
if errorlevel 1 echo Installation did not complete. Read the error above.
pause
