@echo off
setlocal DisableDelayedExpansion
for %%I in ("%~dp0..") do set "IC_RELEASE_ROOT=%%~fI"
set "IC_OPENMSX=C:\Program Files\openMSX\openmsx.exe"
if not defined IC_MACHINE goto usage
if "%~1"=="" (
    set "IC_ROM=%IC_RELEASE_ROOT%\illusion_city_v0.5.rom"
) else (
    for %%I in ("%~1") do set "IC_ROM=%%~fI"
)
if "%~1"=="" if not exist "%IC_ROM%" set "IC_ROM=%IC_RELEASE_ROOT%\rcd\illusion_city_v0.5.rom"
if not exist "%IC_ROM%" goto missing_rom
if not exist "%IC_OPENMSX%" goto missing_emulator
set "OPENMSX_SYSTEM_DATA=C:\Program Files\openMSX\share"
set "OPENMSX_HOME=%IC_RELEASE_ROOT%\.local\openmsx-user"
set "OPENMSX_USER_DATA=%OPENMSX_HOME%\share"
if not exist "%OPENMSX_USER_DATA%\machines" mkdir "%OPENMSX_USER_DATA%\machines"
if not exist "%OPENMSX_USER_DATA%\machines" goto profile_error
copy /y "%~dp0machines\IC_MSX2_FM_256.xml" "%OPENMSX_USER_DATA%\machines\IC_MSX2_FM_256.xml" >nul
if errorlevel 1 goto profile_error
copy /y "%~dp0machines\IC_MSX2PLUS_FM_256.xml" "%OPENMSX_USER_DATA%\machines\IC_MSX2PLUS_FM_256.xml" >nul
if errorlevel 1 goto profile_error
echo Starting Illusion City - %IC_MACHINE%
start "" /D "%IC_RELEASE_ROOT%" "%IC_OPENMSX%" -machine "%IC_MACHINE%" -carta "%IC_ROM%" -romtype ASCII16-X %IC_FM_EXTENSION%
if errorlevel 1 goto launch_error
exit /b 0
:missing_rom
echo The patched Illusion City ROM was not found.
echo Put illusion_city_v0.5.rom beside the run_*.bat files, or in the rcd folder.
echo You can also drag your patched ROM onto a launcher.
goto failed
:missing_emulator
echo openMSX was not found at "%IC_OPENMSX%".
echo Install openMSX in C:\Program Files\openMSX and provide the machine system ROMs.
goto failed
:profile_error
echo Cannot prepare the openMSX profile. Extract the complete package into a writable folder.
goto failed
:launch_error
echo Could not start openMSX. See README.txt for setup instructions.
goto failed
:usage
echo Use run_msx2.bat, run_msx2plus.bat or run_tr.bat in the release folder.
:failed
pause
exit /b 1
