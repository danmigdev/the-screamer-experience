@echo off
rem Launch the current TSE version with validated local assets.
setlocal
set "PYTHON=python"
if exist "C:\Python312\python.exe" set "PYTHON=C:\Python312\python.exe"
if defined S1_PYTHON set "PYTHON=%S1_PYTHON%"
if defined TSE_PYTHON set "PYTHON=%TSE_PYTHON%"
"%PYTHON%" -I "%~dp0tools\run_tse.py" %*
exit /b %errorlevel%
