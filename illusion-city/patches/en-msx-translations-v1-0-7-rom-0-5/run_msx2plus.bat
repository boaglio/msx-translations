@echo off
setlocal DisableDelayedExpansion
set "IC_MACHINE=IC_MSX2PLUS_FM_256"
set "IC_FM_EXTENSION="
call "%~dp0openmsx\launch.bat" "%~1"
exit /b %errorlevel%
