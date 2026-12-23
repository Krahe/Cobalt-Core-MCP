@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "rc=1"
set "ERRORLEVEL="
set "GAME_RELAY_VM_SHARE="
set "root=%~dp0"
title Game VM Relay - Check Link
pushd "%SystemRoot%\System32" >nul 2>&1 || goto end
if not exist "%root%Relay.py" goto incomplete
if exist "%root%runtime\python.exe" goto start
if not exist "%root%Prepare Runtime.cmd" goto incomplete
pushd "%root%" || goto done
call ".\Prepare Runtime.cmd"
set "setup_result=%errorlevel%"
popd
if not "%setup_result%"=="0" goto done
:start
"%root%runtime\python.exe" -I -B -u -X utf8 "%root%Relay.py" check
set "rc=%errorlevel%"
goto done
:incomplete
echo Missing relay files. Use Extract All on the original ZIP.
:done
popd
:end
if not "%GAME_RELAY_NO_PAUSE%"=="1" pause
exit /b %rc%
