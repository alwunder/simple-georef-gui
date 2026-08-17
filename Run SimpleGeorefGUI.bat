@echo off
setlocal EnableExtensions DisableDelayedExpansion
title SimpleGeorefGUI

set "PROJECT_ROOT=%~dp0"
set "BOOTSTRAP_PYTHON="

call :TryRegistry "HKLM\SOFTWARE\ESRI\ArcGISPro"
if defined BOOTSTRAP_PYTHON goto FoundPython

call :TryRegistry "HKCU\SOFTWARE\ESRI\ArcGISPro"
if defined BOOTSTRAP_PYTHON goto FoundPython

call :TryInstall "%ProgramW6432%\ArcGIS\Pro"
if defined BOOTSTRAP_PYTHON goto FoundPython

call :TryInstall "%ProgramFiles%\ArcGIS\Pro"
if defined BOOTSTRAP_PYTHON goto FoundPython

call :TryInstall "%LOCALAPPDATA%\Programs\ArcGIS\Pro"
if defined BOOTSTRAP_PYTHON goto FoundPython

set "BOOTSTRAP_LOG=%LOCALAPPDATA%\SimpleGeorefGUI\logs\bootstrap.log"
if not exist "%LOCALAPPDATA%\SimpleGeorefGUI\logs" mkdir "%LOCALAPPDATA%\SimpleGeorefGUI\logs" >nul 2>&1
(
  echo [%DATE% %TIME%] ArcGIS Pro Python discovery failed.
  echo User: %USERNAME%
  echo Machine: %COMPUTERNAME%
)>>"%BOOTSTRAP_LOG%" 2>nul

echo.
echo SimpleGeorefGUI could not find ArcGIS Pro on this computer.
echo.
echo ArcGIS Pro must be installed before SimpleGeorefGUI can be configured.
echo.
echo Diagnostic log:
echo %BOOTSTRAP_LOG%
echo.
pause
exit /b 2

:FoundPython
"%BOOTSTRAP_PYTHON%" -I "%PROJECT_ROOT%deployment\setup_environment.py" %*
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" pause
exit /b %RESULT%

:TryRegistry
set "REGISTRY_KEY=%~1"
set "PYTHON_ROOT="
set "INSTALL_ROOT="
for /f "tokens=2,*" %%A in ('"%SystemRoot%\System32\reg.exe" query "%REGISTRY_KEY%" /v PythonCondaRoot 2^>nul ^| "%SystemRoot%\System32\findstr.exe" /I "PythonCondaRoot"') do set "PYTHON_ROOT=%%B"
if defined PYTHON_ROOT if exist "%PYTHON_ROOT%\envs\arcgispro-py3\python.exe" set "BOOTSTRAP_PYTHON=%PYTHON_ROOT%\envs\arcgispro-py3\python.exe"
if defined BOOTSTRAP_PYTHON exit /b 0
for /f "tokens=2,*" %%A in ('"%SystemRoot%\System32\reg.exe" query "%REGISTRY_KEY%" /v InstallDir 2^>nul ^| "%SystemRoot%\System32\findstr.exe" /I "InstallDir"') do set "INSTALL_ROOT=%%B"
if defined INSTALL_ROOT call :TryInstall "%INSTALL_ROOT%"
exit /b 0

:TryInstall
set "INSTALL_ROOT=%~1"
if exist "%INSTALL_ROOT%\bin\Python\envs\arcgispro-py3\python.exe" set "BOOTSTRAP_PYTHON=%INSTALL_ROOT%\bin\Python\envs\arcgispro-py3\python.exe"
exit /b 0

