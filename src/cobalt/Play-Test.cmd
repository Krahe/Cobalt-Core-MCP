@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "root=%~dp0"
set "rc=1"
set "ERRORLEVEL="
echo Cobalt Core MCP - Play on the test profile
echo.
pushd "%SystemRoot%\System32" >nul 2>&1 || goto no_system
if not exist "%root%setup_windows.py" goto incomplete
if not exist "%root%.venv\Scripts\python.exe" goto no_setup
"%root%.venv\Scripts\python.exe" -I -B -X utf8 "%root%setup_windows.py" --play-test
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Test launch stopped. Check the message above before trying again.
goto done

:no_setup
echo Double-click Setup.cmd and complete setup before using Play-Test.cmd.
goto done
:incomplete
echo Missing setup_windows.py. Extract the entire Windows preview ZIP into a new folder.
:done
popd
goto finish
:no_system
echo Windows could not open its System32 folder. Test launch did not start.
:finish
if not "%rc%"=="0" if not "%COBALT_NO_PAUSE%"=="1" pause
exit /b %rc%
