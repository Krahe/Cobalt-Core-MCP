@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "root=%~dp0"
set "rc=1"
set "ERRORLEVEL="
echo Cobalt Core MCP - Setup
echo.
rem Never search the launch folder for programs or their DLLs.
pushd "%SystemRoot%\System32" >nul 2>&1 || goto no_system
if not exist "%root%setup_windows.py" goto incomplete

rem Ask only for an installed interpreter, even with a configured launcher.
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYLAUNCHER_ALWAYS_INSTALL="
set "PYLAUNCHER_DRYRUN="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
for %%P in (python.exe) do set "onpath=%%~$PATH:P"
for %%P in (py.exe) do set "launcher=%%~$PATH:P"
set "selector="
rem Skip zero-byte Store aliases. Check standard installs even if an alias is first.
for %%P in (
    "%onpath%"
    "%LocalAppData%\Programs\Python\Python314\python.exe"
    "%LocalAppData%\Python\pythoncore-3.14-64\python.exe"
    "%LocalAppData%\Python\pythoncore-3.14\python.exe"
    "%ProgramFiles%\Python314\python.exe"
    "%SystemDrive%\Python314\python.exe"
) do if exist "%%~P" if not "%%~zP"=="0" (
    set "runner=%%~P"
    call :probe
    if not errorlevel 1 goto run
)
set "selector=-3.14"
for %%P in (
    "%launcher%"
    "%SystemRoot%\py.exe"
    "%LocalAppData%\Programs\Python\Launcher\py.exe"
) do if exist "%%~P" if not "%%~zP"=="0" (
    set "runner=%%~P"
    call :probe
    if not errorlevel 1 goto run
)
echo Setup could not find a working Python 3.14 installation.
echo Install the full standard x64 Windows version of Python 3.14 from https://www.python.org/downloads/windows/
echo Include pip and the Python launcher or add Python to PATH.
echo Then double-click Setup.cmd again.
goto done

:probe
"%runner%" %selector% -I -B -X utf8 -c "import sys, sysconfig, venv, ensurepip; sys.exit(sys.implementation.name != 'cpython' or sys.version_info[:2] != (3, 14) or sysconfig.get_platform() != 'win-amd64' or bool(sysconfig.get_config_var('Py_GIL_DISABLED')))" >nul 2>&1
if "%errorlevel%"=="0" exit /b 0
exit /b 1

:run
"%runner%" %selector% -I -B -X utf8 "%root%setup_windows.py" --interactive
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Setup stopped. Check the message above before trying again.
goto done

:incomplete
echo Missing setup_windows.py. Extract the entire Windows preview ZIP into a new folder.
:done
popd
goto finish
:no_system
echo Windows could not open its System32 folder. Setup did not start.
:finish
if not "%COBALT_NO_PAUSE%"=="1" pause
exit /b %rc%
