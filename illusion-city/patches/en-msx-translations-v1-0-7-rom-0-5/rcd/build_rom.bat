@echo off
setlocal
if "%~8"=="" goto usage
if not "%~9"=="" goto usage
where py >nul 2>nul
if errorlevel 1 (
    python "%~dp0rcd_apply.py" "%~dp0icrom_0.5.rcd" "%~1" "%~2" "%~3" "%~4" "%~5" "%~6" "%~7" "%~8" -o "%~dp0illusion_city_v0.5.rom" --strict --delete-on-mismatch
) else (
    py -3 "%~dp0rcd_apply.py" "%~dp0icrom_0.5.rcd" "%~1" "%~2" "%~3" "%~4" "%~5" "%~6" "%~7" "%~8" -o "%~dp0illusion_city_v0.5.rom" --strict --delete-on-mismatch
)
exit /b %errorlevel%
:usage
echo Usage: build_rom.bat Disk1.dsk Disk2.dsk Disk3.dsk Disk4.dsk Disk5.dsk Disk6.dsk Disk7.dsk Disk8.dsk
exit /b 1
