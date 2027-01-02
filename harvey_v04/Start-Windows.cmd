@echo off
cd /d "%~dp0"
py -3 -I Harvey-Review.pyz
if errorlevel 1 pause
