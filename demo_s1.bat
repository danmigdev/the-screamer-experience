@echo off
rem Compatibility entry point; the current product launcher is tse.bat.
call "%~dp0tse.bat" %*
exit /b %errorlevel%
