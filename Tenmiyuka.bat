@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Tenmiyuka
chcp 65001 >nul
pushd "%~dp0" || (
    echo [ERROR] Cannot access the project folder.
    pause
    exit /b 1
)
if not exist "bootstrap\launch.ps1" (
    echo [ERROR] bootstrap\launch.ps1 is missing. Extract the entire project.
    set "RESULT=1"
    goto done
)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File ".\bootstrap\launch.ps1" %*
set "RESULT=%ERRORLEVEL%"
:done
popd
if not "%RESULT%"=="0" echo [ERROR] Tenmiyuka stopped with code %RESULT%.
if /i not "%TENMIYUKA_NO_PAUSE%"=="1" pause
exit /b %RESULT%
