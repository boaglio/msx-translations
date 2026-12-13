@echo off
setlocal DisableDelayedExpansion
set "IC_MACHINE=Panasonic_FS-A1GT"
set "IC_FM_EXTENSION="
call "%~dp0openmsx\launch.bat" "%~1"
exit /b %errorlevel%
